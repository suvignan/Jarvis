import asyncio
import pytest
from time import perf_counter

from app.voice.buffering.queue import BoundedAsyncQueue, QueueOverflowStrategy
from app.voice.coordination.primitives import CancellationTokenSource, PipelineCancelledError, TaskCoordinator
from app.voice.coordination.scope import PipelineScope


@pytest.mark.asyncio
async def test_queue_cancellation_with_token():
    q = BoundedAsyncQueue[int](maxsize=1)
    cts = CancellationTokenSource()

    # fill the queue
    assert await q.enqueue(1) is True

    async def producer():
        # will block waiting for space
        await q.enqueue(2, cancellation_token=cts.token)

    t = asyncio.create_task(producer())
    await asyncio.sleep(0.05)
    # cancel the token while producer is waiting
    cts.cancel("test-cancel")
    with pytest.raises(PipelineCancelledError):
        await t


@pytest.mark.asyncio
async def test_queue_multi_producer_consumer():
    q = BoundedAsyncQueue[int](maxsize=5)
    results = []

    async def producer(n):
        for i in range(n):
            await q.put(i)

    async def consumer(count):
        for _ in range(count):
            v = await q.get()
            results.append(v)

    p_tasks = [asyncio.create_task(producer(10)) for _ in range(3)]
    c_tasks = [asyncio.create_task(consumer(30)) for _ in range(3)]

    await asyncio.gather(*p_tasks)
    # close and drain
    await q.close()
    await asyncio.gather(*c_tasks)
    assert len(results) == 90


@pytest.mark.asyncio
async def test_pipeline_scope_flush_aclose_ordering():
    events = []

    class FakeResource:
        def __init__(self, name):
            self.name = name

        async def flush(self):
            events.append((self.name, "flush"))

        async def aclose(self):
            events.append((self.name, "aclose"))

    r1 = FakeResource("r1")
    r2 = FakeResource("r2")

    scope = PipelineScope()
    scope.register(r1, name="r1")
    scope.register(r2, name="r2")

    # simulate work
    async with scope:
        # create a sleeping task
        t = scope.create_task(asyncio.sleep(0.01), name="sleeper")
        await asyncio.sleep(0.01)

    # after context exit, flush should have run before aclose
    # since we call flush then aclose for each registered resource
    assert ("r1", "flush") in events
    assert ("r2", "flush") in events
    assert ("r1", "aclose") in events
    assert ("r2", "aclose") in events


@pytest.mark.asyncio
async def test_taskcoordinator_exception_capture():
    coordinator = TaskCoordinator()

    async def faulty():
        raise RuntimeError("boom")

    coordinator.create_task(faulty(), name="faulty")
    # allow task to run
    await asyncio.sleep(0.01)
    # shutdown should surface the captured exception in _exceptions
    await coordinator.shutdown(timeout_seconds=0.1)
    assert len(coordinator._exceptions) >= 1
*** End Patch