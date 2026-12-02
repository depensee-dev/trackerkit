import httpx
from jira.exceptions import JIRAError

from trackerkit.domain.errors import (
    AuthenticationError,
    ConflictError,
    ProviderCapabilityError,
    ProviderError,
    RateLimitError,
)


def raise_jira_error(error: JIRAError) -> None:
    retry_after = error.response.headers.get("Retry-After") if error.response is not None else None
    _raise_for_status(
        error.status_code,
        error.text or "Unknown Jira error.",
        retry_after=retry_after,
        cause=error,
    )


def raise_jira_http_error(response: httpx.Response) -> None:
    try:
        payload = response.json()
    except ValueError:
        payload = None
    message = response.text[:500]
    if isinstance(payload, dict):
        messages = payload.get("errorMessages")
        if isinstance(messages, list) and messages:
            message = "; ".join(str(item) for item in messages)
    _raise_for_status(
        response.status_code,
        message,
        retry_after=response.headers.get("Retry-After"),
        cause=None,
    )


def _raise_for_status(
    status_code: int | None,
    message: str,
    *,
    retry_after: str | None,
    cause: Exception | None,
) -> None:
    if status_code in (401, 403):
        raise AuthenticationError(
            f"Jira authentication failed or access was denied (HTTP {status_code}): {message}"
        ) from cause
    if status_code == 429:
        try:
            retry_after_seconds = float(retry_after) if retry_after is not None else None
        except ValueError:
            retry_after_seconds = None
        raise RateLimitError(
            f"Jira rate limit exceeded: {message}",
            retry_after_seconds=retry_after_seconds,
        ) from cause
    if status_code == 409:
        raise ConflictError(f"Jira update conflict (HTTP 409): {message}") from cause
    if status_code == 404:
        raise ProviderError(f"Jira resource was not found: {message}") from cause
    raise ProviderError(f"Jira request failed (HTTP {status_code}): {message}") from cause


def raise_jira_project_creation_error(error: RuntimeError) -> None:
    message = str(error)
    if "issueSecurityScheme" in message or "permissionScheme" in message:
        raise ProviderCapabilityError(
            "Jira project creation requires project scheme access or Jira admin permissions on this instance."
        ) from error
    raise ProviderError(message) from error
