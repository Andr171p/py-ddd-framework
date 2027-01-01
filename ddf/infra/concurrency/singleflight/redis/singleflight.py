from typing import Self

import asyncio
from contextlib import suppress
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from ddf.application.concurrency.singleflight import Operation
from ddf.application.concurrency.singleflight.exceptions import (
    SingleFlightFailedError,
    SingleFlightLeaseLostError,
    SingleFlightTimeoutError,
)
from ddf.infra.concurrency.singleflight import metrics
from ddf.infra.concurrency.singleflight.local import LocalSingleFlight
from ddf.infra.serialization import Serializer

from .config import SingleFlightConfig
from .coordination import RedisCoordination
from .types import FlightStatus, Result
from .waiting import Polling, PubSub
from .waiting.pubsub import Listener

_DEFAULT_WAITING = Polling()


class RedisSingleFlight[T]:
    """Объединяет вызовы между репликами. Используйте Redis с decode_responses=False.

    Один namespace требует одинаковой схемы результата и семантики ключа.
    При сбоях возможен повтор работы. Для PubSub закрывайте экземпляр через async with или aclose().
    """

    def __init__(
        self,
        redis: Redis,
        serializer: Serializer[T],
        *,
        namespace: str,
        waiting: Polling | PubSub = _DEFAULT_WAITING,
        config: SingleFlightConfig | None = None,
    ) -> None:
        self._config = config or SingleFlightConfig()
        self._serializer = serializer
        self._local = LocalSingleFlight[T]()

        interval = waiting.max_interval if isinstance(waiting, Polling) else waiting.fallback_interval
        if interval >= self._config.result_ttl:
            raise ValueError("result_ttl must exceed the maximum waiting interval")

        self._coordination = RedisCoordination(
            redis,
            namespace,
            self._config,
            notify=isinstance(waiting, PubSub),
        )
        self._waiting = (
            waiting if isinstance(waiting, Polling) else Listener(redis, self._coordination.channel, waiting)
        )

    async def run(self, key: str, operation: Operation[T]) -> T:
        """Выполняет операцию или получает результат текущего выполнения того же ключа."""

        return await self._local.run(key, lambda: self._run(self._coordination.key(key), operation))

    async def _run(self, key: str, operation: Operation[T]) -> T:
        flight = await self._coordination.join(key)

        labels = {"backend": "redis", "role": "leader" if flight.leader else "follower"}
        metrics.calls.add(1, labels)

        loop = asyncio.get_running_loop()
        start = loop.time()

        try:
            if flight.leader:
                return await self._execute(key, flight.id, operation)
            return await self._wait(key, flight.id)
        except SingleFlightLeaseLostError:
            metrics.failures.add(1, {**labels, "reason": "lease_lost"})
            raise
        except SingleFlightTimeoutError:
            metrics.failures.add(1, {**labels, "reason": "timeout"})
            raise
        except Exception:
            metrics.failures.add(1, {**labels, "reason": "failure"})
            raise
        finally:
            metrics.duration.record(loop.time() - start, labels)

    async def _wait(self, key: str, flight_id: UUID) -> T:
        timeout = asyncio.timeout(self._config.wait_timeout.total_seconds())

        try:
            async with timeout:
                result = await self._waiting.wait(
                    flight_id,
                    lambda: self._coordination.inspect(key, flight_id),
                )
        except TimeoutError as exc:
            if timeout.expired():
                raise SingleFlightTimeoutError() from exc
            raise

        # noinspection PyUnreachableCode
        match result.status:
            case FlightStatus.SUCCEEDED:
                return self._serializer.loads(result.value)
            case FlightStatus.FAILED:
                raise SingleFlightFailedError()
            case FlightStatus.TIMED_OUT:
                raise SingleFlightTimeoutError()
            case _:
                raise SingleFlightLeaseLostError()

    async def _renew(self, key: str, flight_id: UUID) -> None:
        while True:
            await asyncio.sleep(self._config.renew_interval.total_seconds())
            if not await self._coordination.renew(key, flight_id):
                raise SingleFlightLeaseLostError()

    async def _execute(self, key: str, flight_id: UUID, operation: Operation[T]) -> T:
        renewal = asyncio.create_task(self._renew(key, flight_id))

        async def invoke() -> T:
            return await operation()

        work = asyncio.create_task(invoke())
        timeout = asyncio.timeout(self._config.operation_timeout.total_seconds())

        try:
            try:
                async with timeout:
                    await asyncio.wait((work, renewal), return_when=asyncio.FIRST_COMPLETED)
                    if renewal.done():
                        renewal.result()

                    value = work.result()
                    payload = self._serializer.dumps(value)

                    if len(payload) > self._config.max_result_size:
                        raise ValueError("SingleFlight result is too large")

            except (Exception, asyncio.CancelledError) as exc:
                work.cancel()
                status = FlightStatus.TIMED_OUT if timeout.expired() else FlightStatus.FAILED

                with suppress(Exception):
                    await self._coordination.publish(key, flight_id, Result(status))

                if timeout.expired():
                    raise SingleFlightTimeoutError() from exc

                raise

            metrics.size.record(len(payload))
            await self._publish(key, flight_id, Result(FlightStatus.SUCCEEDED, payload))
            return value
        finally:
            renewal.cancel()
            work.cancel()
            await asyncio.gather(renewal, work, return_exceptions=True)

    async def _publish(self, key: str, flight_id: UUID, result: Result) -> None:
        try:
            if await self._coordination.publish(key, flight_id, result):
                return
        except (RedisConnectionError, RedisTimeoutError):
            if await self._coordination.inspect(key, flight_id) != result:
                raise
            return

        # Redis мог повторить команду после потери ответа.
        if await self._coordination.inspect(key, flight_id) != result:
            raise SingleFlightLeaseLostError()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Останавливает операции и подписку, оставив клиент Redis открытым."""

        await self._local.aclose()
        if isinstance(self._waiting, Listener):
            await self._waiting.aclose()
