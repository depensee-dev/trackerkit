from trackerkit.domain.enums import ConnectionErrorKind


class TrackerClientError(Exception):
    """Base exception for the package."""


class ConfigurationError(TrackerClientError):
    """Raised when client configuration is invalid."""


class AuthenticationError(TrackerClientError):
    """Raised when provider authentication fails."""


class ProviderError(TrackerClientError):
    """Raised when a provider-specific operation fails."""


class ProviderCapabilityError(TrackerClientError):
    """Raised when a provider does not support a requested capability."""


class ClientClosedError(TrackerClientError):
    """Raised when an operation is attempted after client shutdown."""


class ConflictError(ProviderError):
    """Raised when a provider rejects a write because of a version conflict."""


class RateLimitError(ProviderError):
    def __init__(self, message: str, *, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


TrackerKitError = TrackerClientError


def get_error_kind(error: Exception) -> ConnectionErrorKind:
    if isinstance(error, AuthenticationError):
        return ConnectionErrorKind.AUTHENTICATION
    if isinstance(error, ConfigurationError):
        return ConnectionErrorKind.CONFIGURATION
    if isinstance(error, ProviderCapabilityError):
        return ConnectionErrorKind.CAPABILITY
    if isinstance(error, ProviderError):
        return ConnectionErrorKind.PROVIDER
    return ConnectionErrorKind.PROVIDER
