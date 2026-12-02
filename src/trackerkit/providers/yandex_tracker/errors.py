from yandex_tracker_client import exceptions as yandex_exceptions

from trackerkit.domain.errors import (
    AuthenticationError,
    ConflictError,
    ProviderError,
    RateLimitError,
)


def raise_yandex_error(error: Exception) -> None:
    if isinstance(error, yandex_exceptions.Forbidden):
        raise AuthenticationError(str(error)) from error
    if isinstance(
        error,
        (yandex_exceptions.Conflict, yandex_exceptions.PreconditionFailed),
    ):
        raise ConflictError(str(error)) from error
    if isinstance(error, yandex_exceptions.TrackerServerError) and error.status_code == 429:
        retry_after = error.response.headers.get("Retry-After")
        try:
            retry_after_seconds = float(retry_after) if retry_after is not None else None
        except ValueError:
            retry_after_seconds = None
        raise RateLimitError(str(error), retry_after_seconds=retry_after_seconds) from error
    if isinstance(
        error,
        (yandex_exceptions.TrackerServerError, yandex_exceptions.TrackerRequestError),
    ):
        raise ProviderError(str(error)) from error
    if isinstance(error, yandex_exceptions.TrackerError):
        raise ProviderError(str(error)) from error
    raise error
