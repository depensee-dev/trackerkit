from __future__ import annotations

import asyncio
from typing import Any

import pytest

from trackerkit.contracts.auth import ProviderAuthConfig
from trackerkit.contracts.config import ConnectionOptions, ExecutionOptions
from trackerkit.domain.enums import Capability, ConnectionErrorKind, Provider
from trackerkit.domain.errors import (
    AuthenticationError,
    ClientClosedError,
    ConfigurationError,
    ProviderError,
)
from trackerkit.domain.models import ConnectionDiagnostic, Task
from trackerkit.factory.client_factory import TaskTrackerClientFactory
from trackerkit.tracker_client import TrackerClient


class _StubAuth(ProviderAuthConfig):
    provider: Any = "stub"


class _StubInner:
    def __init__(self, config: _StubAuth, **kwargs: Any) -> None:
        self.provider = config.provider
        self.diagnostics = [_make_diagnostic(is_connected=True)]
        self.calls = 0
        self.active_calls = 0
        self.max_active_calls = 0
        self.task_calls = 0
        self.closed = False
        self.diagnostic_started: asyncio.Event | None = None
        self.diagnostic_release: asyncio.Event | None = None
        self.task_started: asyncio.Event | None = None
        self.task_release: asyncio.Event | None = None

    @property
    def capabilities(self) -> frozenset[Capability]:
        return frozenset({Capability.GET_TASK})

    async def get_connection_diagnostic(self) -> ConnectionDiagnostic:
        self.calls += 1
        self.active_calls += 1
        self.max_active_calls = max(self.max_active_calls, self.active_calls)
        if self.diagnostic_started is not None:
            self.diagnostic_started.set()
        if self.diagnostic_release is not None:
            await self.diagnostic_release.wait()
        else:
            await asyncio.sleep(0)
        self.active_calls -= 1
        index = min(self.calls - 1, len(self.diagnostics) - 1)
        return self.diagnostics[index]

    async def get_task(self, task_id: str) -> Task:
        self.task_calls += 1
        if self.task_started is not None:
            self.task_started.set()
        if self.task_release is not None:
            await self.task_release.wait()
        return Task(id=task_id, title="t")

    async def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def unregister_stub_provider():
    yield
    TaskTrackerClientFactory.unregister("stub")


def _build_dummy_client(
    *,
    connection: ConnectionOptions | None = None,
) -> TrackerClient:
    TaskTrackerClientFactory.register("stub", _StubAuth, _StubInner)
    return TrackerClient(_StubAuth(), connection=connection)


def _make_diagnostic(
    *,
    is_connected: bool,
    error_kind: ConnectionErrorKind | None = None,
    message: str | None = None,
) -> ConnectionDiagnostic:
    return ConnectionDiagnostic(
        provider=Provider.GITHUB,
        is_connected=is_connected,
        error_kind=error_kind,
        message=message,
    )


@pytest.mark.parametrize(
    ("kind", "error_type"),
    [
        (ConnectionErrorKind.AUTHENTICATION, AuthenticationError),
        (ConnectionErrorKind.CONFIGURATION, ConfigurationError),
        (ConnectionErrorKind.PROVIDER, ProviderError),
        (ConnectionErrorKind.CAPABILITY, ProviderError),
        (None, ProviderError),
    ],
)
def test_connection_error_mapping(kind, error_type) -> None:
    client = _build_dummy_client()
    error = client._connection.error_for(
        _make_diagnostic(is_connected=False, error_kind=kind, message="bad")
    )
    assert isinstance(error, error_type)
    assert "bad" in str(error)


@pytest.mark.asyncio
async def test_cache_avoids_repeat_provider_calls() -> None:
    client = _build_dummy_client()
    stub = client._client

    await client.get_task("T1")
    await client.get_task("T2")
    await client.get_task("T3")

    assert stub.calls == 1
    assert stub.task_calls == 3


@pytest.mark.asyncio
async def test_concurrent_calls_share_one_connection_check() -> None:
    client = _build_dummy_client()
    stub = client._client

    await asyncio.gather(*(client.get_task(f"T{index}") for index in range(8)))

    assert stub.calls == 1
    assert stub.max_active_calls == 1
    assert stub.task_calls == 8


@pytest.mark.asyncio
async def test_check_connection_populates_cache() -> None:
    client = _build_dummy_client()
    stub = client._client

    assert await client.check_connection()
    await client.get_task("T1")

    assert stub.calls == 1


@pytest.mark.asyncio
async def test_verify_each_call_disables_cache() -> None:
    client = _build_dummy_client(connection=ConnectionOptions(verify_each_call=True))
    stub = client._client

    await client.get_task("T1")
    await client.get_task("T2")

    assert stub.calls == 2


@pytest.mark.asyncio
async def test_zero_ttl_disables_cache() -> None:
    client = _build_dummy_client(connection=ConnectionOptions(check_ttl_seconds=0))
    stub = client._client

    await client.get_task("T1")
    await client.get_task("T2")

    assert stub.calls == 2


@pytest.mark.asyncio
async def test_invalidate_cache_forces_reverify() -> None:
    client = _build_dummy_client()
    stub = client._client

    await client.get_task("T1")
    client.invalidate_connection_cache()
    await client.get_task("T2")

    assert stub.calls == 2


@pytest.mark.asyncio
async def test_invalidation_during_check_prevents_stale_cache_write() -> None:
    client = _build_dummy_client()
    stub = client._client
    stub.diagnostic_started = asyncio.Event()
    stub.diagnostic_release = asyncio.Event()

    first = asyncio.create_task(client.get_task("T1"))
    await stub.diagnostic_started.wait()
    client.invalidate_connection_cache()
    stub.diagnostic_release.set()
    await first
    await client.get_task("T2")

    assert stub.calls == 2


@pytest.mark.asyncio
async def test_failed_check_does_not_populate_cache() -> None:
    client = _build_dummy_client()
    stub = client._client
    stub.diagnostics = [
        _make_diagnostic(
            is_connected=False,
            error_kind=ConnectionErrorKind.AUTHENTICATION,
            message="bad",
        ),
        _make_diagnostic(is_connected=True),
    ]

    with pytest.raises(AuthenticationError):
        await client.get_task("T1")
    await client.get_task("T2")

    assert stub.calls == 2


@pytest.mark.asyncio
async def test_close_waits_for_active_operation_and_rejects_new_calls() -> None:
    client = _build_dummy_client()
    stub = client._client
    await client.check_connection()
    stub.task_started = asyncio.Event()
    stub.task_release = asyncio.Event()

    operation = asyncio.create_task(client.get_task("T1"))
    await stub.task_started.wait()
    closing = asyncio.create_task(client.close())
    await asyncio.sleep(0)
    assert not closing.done()

    stub.task_release.set()
    await operation
    await closing
    assert stub.closed

    with pytest.raises(ClientClosedError):
        await client.get_task("T2")


@pytest.mark.asyncio
async def test_custom_provider_round_trip_and_capabilities() -> None:
    client = _build_dummy_client()

    assert client.provider == "stub"
    assert client.supports(Capability.GET_TASK)
    assert not client.supports(Capability.LIST_USERS)


@pytest.mark.parametrize(
    "options",
    [
        ConnectionOptions,
        ExecutionOptions,
    ],
)
def test_options_reject_invalid_values(options) -> None:
    if options is ConnectionOptions:
        with pytest.raises(ConfigurationError):
            options(timeout_seconds=0)
        with pytest.raises(ConfigurationError):
            options(check_ttl_seconds=-1)
    else:
        with pytest.raises(ConfigurationError):
            options(max_retries=-1)
        with pytest.raises(ConfigurationError):
            options(max_concurrency=0)
