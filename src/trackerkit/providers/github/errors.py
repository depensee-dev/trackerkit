import httpx

from trackerkit.domain.errors import (
    AuthenticationError,
    ConflictError,
    ProviderError,
    RateLimitError,
)


class GitHubNotFoundError(ProviderError):
    pass


class GitHubForbiddenError(ProviderError):
    """The token cannot see this resource. Distinct from a rate limit."""


def raise_github_error(response: httpx.Response, method: str, path: str) -> None:
    try:
        payload = response.json()
    except ValueError:
        payload = None
    message = payload.get("message") if isinstance(payload, dict) else None
    detail = message or response.text[:500] or "GitHub API request failed."
    error_message = f"GitHub API {method} {path} returned {response.status_code}: {detail}"
    accepted_permissions = response.headers.get("x-accepted-github-permissions")
    if accepted_permissions:
        error_message = f"{error_message}; accepted permissions: {accepted_permissions}"
    is_rate_limit = False
    if response.status_code in {403, 429}:
        retry_after = response.headers.get("retry-after")
        reset = response.headers.get("x-ratelimit-reset")
        remaining = response.headers.get("x-ratelimit-remaining")
        is_rate_limit = (
            response.status_code == 429
            or retry_after is not None
            or remaining == "0"
            or "rate limit" in detail.casefold()
        )
        if retry_after:
            error_message = f"{error_message}; retry after {retry_after} seconds"
        elif is_rate_limit and reset:
            error_message = f"{error_message}; rate limit resets at Unix timestamp {reset}"
    if response.status_code == 401:
        raise AuthenticationError(error_message)
    if is_rate_limit:
        retry_after = response.headers.get("retry-after")
        try:
            retry_after_seconds = float(retry_after) if retry_after is not None else None
        except ValueError:
            retry_after_seconds = None
        raise RateLimitError(error_message, retry_after_seconds=retry_after_seconds)
    if response.status_code == 404:
        raise GitHubNotFoundError(error_message)
    if response.status_code == 403:
        raise GitHubForbiddenError(error_message)
    if response.status_code == 409:
        raise ConflictError(error_message)
    raise ProviderError(error_message)
