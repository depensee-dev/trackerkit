import asyncio
import threading
import time

import pytest

from trackerkit._execution import SyncSdkExecutor
from trackerkit.domain.errors import ClientClosedError


@pytest.mark.asyncio
async def test_sync_executor_serializes_calls() -> None:
    executor = SyncSdkExecutor()
    active = 0
    max_active = 0
    lock = threading.Lock()

    def operation() -> None:
        nonlocal active, max_active
        with lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.005)
        with lock:
            active -= 1

    await asyncio.gather(*(executor.run(operation) for _ in range(8)))

    assert max_active == 1
    await executor.close(lambda: None)


@pytest.mark.asyncio
async def test_sync_executor_waits_for_thread_on_cancellation() -> None:
    executor = SyncSdkExecutor()
    started = threading.Event()
    finished = threading.Event()

    def operation() -> None:
        started.set()
        time.sleep(0.02)
        finished.set()

    task = asyncio.create_task(executor.run(operation))
    await asyncio.to_thread(started.wait)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert finished.is_set()
    await executor.close(lambda: None)


@pytest.mark.asyncio
async def test_sync_executor_close_waits_and_rejects_new_calls() -> None:
    executor = SyncSdkExecutor()
    started = threading.Event()
    closed = False

    def operation() -> None:
        started.set()
        time.sleep(0.02)

    task = asyncio.create_task(executor.run(operation))
    await asyncio.to_thread(started.wait)

    def close() -> None:
        nonlocal closed
        closed = True

    closing = asyncio.create_task(executor.close(close))
    assert not closing.done()
    await task
    await closing
    assert closed

    with pytest.raises(ClientClosedError):
        await executor.run(lambda: None)
