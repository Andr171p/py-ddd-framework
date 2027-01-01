import asyncio
from unittest.mock import AsyncMock

import pytest

from ddf.application.concurrency.singleflight.exceptions import SingleFlightError
from ddf.infra.concurrency.singleflight import LocalSingleFlight


async def test_coalesce_and_forget():
    flight = LocalSingleFlight()
    release = asyncio.Event()
    operation = AsyncMock(side_effect=release.wait)
    tasks = [asyncio.create_task(flight.run("a", operation)) for _ in range(100)]
    async with asyncio.timeout(3):
        assert await flight.run("b", AsyncMock(return_value=None)) is None
        release.set()
        assert all(await asyncio.gather(*tasks))
    operation.assert_awaited_once()
    assert await flight.run("a", AsyncMock(return_value="new")) == "new"


async def test_cancel_first_caller():
    flight = LocalSingleFlight()
    started = asyncio.Event()
    release = asyncio.Event()

    async def load():
        started.set()
        return await release.wait()

    first = asyncio.create_task(flight.run("key", load))
    await started.wait()
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    other = asyncio.create_task(flight.run("key", AsyncMock(side_effect=AssertionError)))
    await asyncio.sleep(0)
    release.set()
    assert await other


async def test_shared_exception_and_retry():
    flight = LocalSingleFlight()
    operation = AsyncMock(side_effect=ValueError("boom"))
    errors = await asyncio.gather(*(flight.run("k", operation) for _ in range(5)), return_exceptions=True)
    operation.assert_awaited_once()
    assert all(isinstance(exc, ValueError) for exc in errors)
    assert await flight.run("k", AsyncMock(return_value=1)) == 1


@pytest.mark.parametrize("eager", [False, True])
async def test_recursive_call_fails_without_deadlock(eager):
    flight = LocalSingleFlight()
    loop = asyncio.get_running_loop()
    previous = loop.get_task_factory()
    try:
        if eager:
            loop.set_task_factory(asyncio.eager_task_factory)
        async with asyncio.timeout(1):
            with pytest.raises(SingleFlightError, match="Recursive"):
                await flight.run("k", lambda: flight.run("k", AsyncMock()))
    finally:
        loop.set_task_factory(previous)


async def test_shutdown():
    flight = LocalSingleFlight()
    started = asyncio.Event()

    async def load():
        started.set()
        await asyncio.Event().wait()

    task = asyncio.create_task(flight.run("k", load))
    await started.wait()
    await flight.aclose()
    with pytest.raises(asyncio.CancelledError):
        await task
    with pytest.raises(SingleFlightError, match="closed"):
        await flight.run("k", load)
