import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress

from trackerkit.domain.errors import ClientClosedError


class OperationGate:
    def __init__(self) -> None:
        self._condition = asyncio.Condition()
        self._close_lock = asyncio.Lock()
        self._active = 0
        self._accepting = True
        self._closed = False

    @asynccontextmanager
    async def operation(self) -> AsyncIterator[None]:
        async with self._condition:
            if not self._accepting:
                raise ClientClosedError("The tracker client is closed.")
            self._active += 1
        try:
            yield
        finally:
            async with self._condition:
                self._active -= 1
                if self._active == 0:
                    self._condition.notify_all()

    async def close(self, close_resource: Callable[[], Awaitable[None]]) -> None:
        async with self._close_lock:
            if self._closed:
                return
            async with self._condition:
                self._accepting = False
                await self._condition.wait_for(lambda: self._active == 0)
            await close_resource()
            async with self._condition:
                self._closed = True
                self._condition.notify_all()


async def run_sync_operation[T](func: Callable[[], T]) -> T:
    task = asyncio.create_task(asyncio.to_thread(func))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        with suppress(Exception):
            await task
        raise


class SyncSdkExecutor:
    def __init__(self) -> None:
        self._run_lock = asyncio.Lock()
        self._gate = OperationGate()

    async def run[T](self, func: Callable[[], T]) -> T:
        async with self._run_lock, self._gate.operation():
            return await run_sync_operation(func)

    async def close(self, close_resource: Callable[[], None]) -> None:
        await self._gate.close(lambda: run_sync_operation(close_resource))
