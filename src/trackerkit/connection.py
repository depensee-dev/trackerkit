import time
from collections.abc import Awaitable, Callable

from trackerkit.contracts.config import ConnectionOptions
from trackerkit.domain.enums import ConnectionErrorKind, Provider
from trackerkit.domain.errors import AuthenticationError, ConfigurationError, ProviderError
from trackerkit.domain.models import ConnectionDiagnostic


class ConnectionGuard:
    def __init__(
        self,
        provider: Provider | str,
        options: ConnectionOptions,
        probe: Callable[[], Awaitable[ConnectionDiagnostic]],
    ) -> None:
        import asyncio

        self._provider = provider
        self._options = options
        self._probe = probe
        self._lock = asyncio.Lock()
        self._last_successful_check_at: float | None = None
        self._generation = 0

    def invalidate(self) -> None:
        self._generation += 1
        self._last_successful_check_at = None

    def error_for(
        self, diagnostic: ConnectionDiagnostic
    ) -> AuthenticationError | ConfigurationError | ProviderError:
        provider_name = getattr(self._provider, "value", self._provider)
        message = diagnostic.message or f"Provider '{provider_name}' connection check failed."
        if diagnostic.error_kind is ConnectionErrorKind.AUTHENTICATION:
            return AuthenticationError(message)
        if diagnostic.error_kind is ConnectionErrorKind.CONFIGURATION:
            return ConfigurationError(message)
        return ProviderError(message)

    async def get_connection_diagnostic(self) -> ConnectionDiagnostic:
        generation = self._generation
        diagnostic = await self._probe()
        self._record(diagnostic, generation)
        return diagnostic

    async def ensure_connection(self) -> None:
        if self._cache_is_fresh():
            return
        async with self._lock:
            if self._cache_is_fresh():
                return
            generation = self._generation
            diagnostic = await self._probe()
            self._record(diagnostic, generation)
            if not diagnostic.is_connected:
                raise self.error_for(diagnostic)

    def _cache_is_fresh(self) -> bool:
        if self._options.verify_each_call or self._options.check_ttl_seconds <= 0:
            return False
        if self._last_successful_check_at is None:
            return False
        elapsed = time.monotonic() - self._last_successful_check_at
        return elapsed < self._options.check_ttl_seconds

    def _record(self, diagnostic: ConnectionDiagnostic, generation: int) -> None:
        if generation != self._generation:
            return
        if diagnostic.is_connected:
            self._last_successful_check_at = time.monotonic()
        else:
            self._last_successful_check_at = None
