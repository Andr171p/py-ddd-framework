import asyncio
from contextlib import closing
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fakeredis.aioredis import FakeRedis
from redis.asyncio import Redis

from ddf.application.concurrency.singleflight.exceptions import (
    SingleFlightFailedError,
    SingleFlightLeaseLostError,
    SingleFlightTimeoutError,
)
from ddf.infra.concurrency.singleflight.redis import Polling, PubSub, RedisSingleFlight, SingleFlightConfig
from ddf.infra.concurrency.singleflight.redis.coordination import RedisCoordination
from ddf.infra.concurrency.singleflight.redis.types import FlightStatus, Result
from ddf.infra.serialization import OrJsonSerializer


@pytest.fixture(scope="module", params=["fake", pytest.param("redis", marks=pytest.mark.integration)])
def server(request):
    if request.param == "fake":
        yield None
        return
    import time

    import docker
    from redis import Redis as SyncRedis
    from redis.exceptions import ConnectionError as RedisConnectionError

    with closing(docker.from_env()) as client:
        container = client.containers.run(
            "redis:8.2-alpine", detach=True, auto_remove=True, ports={"6379/tcp": ("127.0.0.1", None)}
        )
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                container.reload()
                if bindings := container.ports.get("6379/tcp"):
                    port = int(bindings[0]["HostPort"])
                    try:
                        with SyncRedis(host="127.0.0.1", port=port, socket_timeout=1) as probe:
                            probe.ping()
                    except RedisConnectionError:
                        pass
                    else:
                        yield port
                        return
                time.sleep(0.1)
            pytest.fail("Redis did not become ready")
        finally:
            container.stop(timeout=2)


@pytest.fixture
async def redis(server):
    async with FakeRedis() if server is None else Redis(host="127.0.0.1", port=server) as client:
        yield client


@pytest.fixture(params=[Polling(), PubSub()])
def waiting(request):
    return request.param


def build(redis, namespace, waiting, **options):
    return RedisSingleFlight(
        redis,
        OrJsonSerializer(str),
        namespace=namespace,
        waiting=waiting,
        config=SingleFlightConfig(**options),
    )


async def test_shared_result_and_new_execution(redis, waiting, monkeypatch):
    namespace = uuid4().hex
    async with build(redis, namespace, waiting) as a, build(redis, namespace, waiting) as b:
        started, release, joined = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def load():
            started.set()
            await release.wait()
            return "привет"

        inspect = b._coordination.inspect

        async def observe(*args):
            result = await inspect(*args)
            joined.set()
            return result

        monkeypatch.setattr(b._coordination, "inspect", observe)
        first = asyncio.create_task(a.run("k", load))
        await asyncio.wait_for(started.wait(), 3)
        forbidden = AsyncMock(side_effect=AssertionError)
        others = [asyncio.create_task(b.run("k", forbidden)) for _ in range(10)]
        await asyncio.wait_for(joined.wait(), 3)
        release.set()
        assert await asyncio.gather(first, *others) == ["привет"] * 11
        forbidden.assert_not_called()
        assert await b.run("k", AsyncMock(return_value="fresh")) == "fresh"
    assert await redis.ping()


async def test_stale_owner_and_binary_payload(redis):
    coord = RedisCoordination(redis, uuid4().hex, SingleFlightConfig(), notify=False)
    key = coord.key("item")
    flights = await asyncio.gather(*(coord.join(key) for _ in range(12)))
    assert sum(f.leader for f in flights) == 1
    old = flights[0].id
    assert {f.id for f in flights} == {old}
    await redis.delete(f"{key}:active")
    new = await coord.join(key)
    assert new.leader and new.id != old
    assert not await coord.renew(key, old)
    assert not await coord.publish(key, old, Result(FlightStatus.FAILED))
    assert (await coord.inspect(key, old)).status == FlightStatus.LOST
    assert await coord.renew(key, new.id)
    data = Result(FlightStatus.SUCCEEDED, b"\x00\xff")
    assert await coord.publish(key, new.id, data)
    next_flight = await coord.join(key)
    assert next_flight.leader
    assert await coord.inspect(key, new.id) == data
    assert (await coord.inspect(key, next_flight.id)).status == FlightStatus.PENDING
    assert await redis.pttl(f"{key}:result:{new.id.hex}") > 0


@pytest.mark.parametrize(
    ("status", "error"),
    [(FlightStatus.FAILED, SingleFlightFailedError), (FlightStatus.TIMED_OUT, SingleFlightTimeoutError)],
)
async def test_remote_errors(redis, waiting, status, error):
    async with build(redis, uuid4().hex, waiting) as flight:
        coord = flight._coordination
        key = coord.key("x")
        owner = await coord.join(key)
        await coord.publish(key, owner.id, Result(status))
        with pytest.raises(error):
            await flight._wait(key, owner.id)


async def test_renewal_and_loss(redis, waiting, monkeypatch):
    async with build(redis, uuid4().hex, waiting, renew_interval=timedelta(milliseconds=15)) as flight:
        coord = flight._coordination
        original = coord.renew
        renewed = asyncio.Event()

        async def observe(*args):
            success = await original(*args)
            renewed.set()
            return success

        monkeypatch.setattr(coord, "renew", observe)
        work = asyncio.create_task(flight.run("a", asyncio.Event().wait))
        await asyncio.wait_for(renewed.wait(), 3)
        await redis.delete(f"{coord.key('a')}:active")
        with pytest.raises(SingleFlightLeaseLostError):
            await work


async def test_failure_cleanup_and_deadlines(redis, waiting):
    short = timedelta(milliseconds=50)
    async with build(
        redis, uuid4().hex, waiting, operation_timeout=short, wait_timeout=short, max_result_size=5
    ) as flight:
        with pytest.raises(TimeoutError, match="upstream"):
            await flight.run("k", AsyncMock(side_effect=TimeoutError("upstream")))
        with pytest.raises(ValueError, match="too large"):
            await flight.run("k", AsyncMock(return_value="too large"))
        with pytest.raises(SingleFlightTimeoutError):
            await flight.run("k", asyncio.Event().wait)
        assert await flight.run("k", AsyncMock(return_value="ok")) == "ok"
        await flight._coordination.join(flight._coordination.key("blocked"))
        with pytest.raises(SingleFlightTimeoutError):
            await flight.run("blocked", AsyncMock(side_effect=AssertionError))


async def wait_for_subscription(redis, channel):
    # Проверяем регистрацию на стороне сервера, а не только отправку SUBSCRIBE.
    while not (await redis.pubsub_numsub(channel))[0][1]:  # noqa: ASYNC110
        await asyncio.sleep(0.01)


async def test_pubsub_wakes_before_fallback(redis):
    async with build(redis, uuid4().hex, PubSub(fallback_interval=timedelta(seconds=10))) as flight:
        coord = flight._coordination
        key = coord.key("item")
        owner = await coord.join(key)
        follower = asyncio.create_task(flight.run("item", AsyncMock(side_effect=AssertionError)))
        async with asyncio.timeout(3):
            await wait_for_subscription(redis, coord.channel)
            await redis.publish(coord.channel, b"garbage")
            await coord.publish(key, owner.id, Result(FlightStatus.SUCCEEDED, b'"done"'))
            assert await follower == "done"
        assert not flight._waiting._events
    assert flight._waiting._task.done()


async def test_pubsub_missing_notification(redis):
    namespace = uuid4().hex
    async with build(redis, namespace, PubSub(fallback_interval=timedelta(milliseconds=40))) as flight:
        coord = RedisCoordination(redis, namespace, SingleFlightConfig(), notify=False)
        key = coord.key("k")
        owner = await coord.join(key)
        follower = asyncio.create_task(flight.run("k", AsyncMock(side_effect=AssertionError)))
        async with asyncio.timeout(3):
            await wait_for_subscription(redis, flight._coordination.channel)
            await coord.publish(key, owner.id, Result(FlightStatus.SUCCEEDED, b'"fallback"'))
            assert await follower == "fallback"


async def test_publish_response_lost(redis, monkeypatch):
    from redis.exceptions import ConnectionError as RedisConnectionError

    async with build(redis, uuid4().hex, Polling()) as flight:
        original = flight._coordination.publish

        async def publish(*args):
            assert await original(*args)
            raise RedisConnectionError("lost reply")

        monkeypatch.setattr(flight._coordination, "publish", publish)
        operation = AsyncMock(return_value="committed")
        assert await flight.run("item", operation) == "committed"
        operation.assert_awaited_once()


async def test_listener_reconnect(redis, monkeypatch):
    from redis.exceptions import ConnectionError as RedisConnectionError

    original = redis.pubsub
    attempts = 0

    def flaky_pubsub():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RedisConnectionError("offline")
        return original()

    monkeypatch.setattr(redis, "pubsub", flaky_pubsub)
    async with build(redis, uuid4().hex, PubSub(fallback_interval=timedelta(seconds=10))) as flight:
        coord = flight._coordination
        key = coord.key("item")
        owner = await coord.join(key)
        follower = asyncio.create_task(flight.run("item", AsyncMock(side_effect=AssertionError)))
        async with asyncio.timeout(3):
            await wait_for_subscription(redis, coord.channel)
            await coord.publish(key, owner.id, Result(FlightStatus.SUCCEEDED, b'"reconnected"'))
            assert await follower == "reconnected"
        assert attempts > 1


async def test_redis_recursive_and_sync_error(redis):
    async with build(redis, uuid4().hex, Polling()) as flight:
        from ddf.application.concurrency.singleflight.exceptions import SingleFlightError

        async with asyncio.timeout(2):
            with pytest.raises(SingleFlightError, match="Recursive"):
                await flight.run("k", lambda: flight.run("k", AsyncMock()))
            with pytest.raises(ZeroDivisionError):
                await flight.run("k", lambda: 1 / 0)
            assert await flight.run("k", AsyncMock(return_value="retry")) == "retry"
