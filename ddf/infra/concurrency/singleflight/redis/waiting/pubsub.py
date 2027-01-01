"""Pub/Sub waiting strategy.

Архитектура:

```
                    RedisSingleFlight
                             │
                      PubSub Listener
                             │
                     Local Wait Registry
                             │
                 ┌───────────┼───────────┐
                 ▼           ▼           ▼
               Event A     Event B     Event C
```

Принцип работы:

```
Worker A                     Redis                     Worker B
   │                           │                           │
   │──── join ────────────────►│                           │
   │◄──── leader ──────────────│                           │
   │                           │◄──────── join ────────────│
   │                           │──────── follower ────────►│
   │                           │                           │
   │                           │                 register waiter
   │                           │                           │
   │                           │◄──────── inspect ─────────│
   │                           │──────── pending ─────────►│
   │                           │                           │
   │     operation()           │                      await event
   │                           │                           │
   │──── publish ─────────────►│                           │
   │                           │──────── notify ──────────►│
   │                           │                           │
   │                           │◄──────── inspect ─────────│
   │                           │──────── result ──────────►│
```
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextvars import Context
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from ddf.infra.concurrency.singleflight import metrics
from ddf.infra.concurrency.singleflight.redis.types import FlightStatus, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class PubSub:
    """Ожидает уведомление Redis и периодически проверяет результат."""

    fallback_interval: timedelta = timedelta(seconds=1)

    def __post_init__(self) -> None:
        if self.fallback_interval <= timedelta():
            raise ValueError("fallback_interval must be positive")


class Listener:
    """Одна подписка на экземпляр. Уведомления только ускоряют проверку результата."""

    def __init__(self, redis: Redis, channel: str, config: PubSub) -> None:
        self._redis = redis
        self._channel = channel
        self._interval = config.fallback_interval.total_seconds()

        self._events: dict[bytes, asyncio.Event] = {}
        self._task: asyncio.Task[None] | None = None

    async def wait(self, flight_id: UUID, inspect: Callable[[], Awaitable[Result]]) -> Result:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._listen(), context=Context())

        event = asyncio.Event()
        self._events[flight_id.bytes] = event

        try:
            while True:
                event.clear()
                result = await inspect()
                if result.status != FlightStatus.PENDING:
                    return result
                try:
                    async with asyncio.timeout(self._interval):
                        await event.wait()
                except TimeoutError:
                    continue
        finally:
            self._events.pop(flight_id.bytes, None)

        raise AssertionError("Unreachable")

    async def _listen(self) -> None:
        delay = 0.1

        while True:
            try:
                async with self._redis.pubsub() as pubsub:
                    await pubsub.subscribe(self._channel)

                    async for message in pubsub.listen():
                        if message["type"] == "subscribe":
                            delay = 0.1
                            for waiter in self._events.values():
                                waiter.set()
                        elif message["type"] == "message":
                            if event := self._events.get(message["data"]):
                                event.set()

            except (RedisError, OSError):
                logger.warning("SingleFlight subscription interrupted", exc_info=True)

            metrics.reconnects.add(1)
            await asyncio.sleep(delay)
            delay = min(5.0, delay * 2)

    async def aclose(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
