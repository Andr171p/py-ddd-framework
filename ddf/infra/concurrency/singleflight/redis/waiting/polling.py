"""Polling waiting strategy (стратегия по умолчанию)

Принцип работы:

```
Follower                  Redis                 Leader
   │                        │                      │
   │──── inspect ──────────►│                      │
   │◄──── pending ──────────│                      │
   │                        │                      │
   │       sleep            │                      │
   │                        │                      │
   │──── inspect ──────────►│                      │
   │◄──── pending ──────────│                      │
   │                        │◄──── publish ─────────│
   │       sleep            │                      │
   │                        │                      │
   │──── inspect ──────────►│                      │
   │◄──── result ───────────│                      │
```

Преимущества:
- Не требует фонового consumer.
- Нет необходимости держать подписку.
- Простая обработка переподключения.
- Хорошо подходит для редких операций.
- Минимальные требования к жизненному циклу.

Недостатки
- Дополнительные обращения к Redis.
- Результат может быть получен с задержкой.
- Нагрузка растёт с количеством ожидающих разных операций.
"""

import asyncio
import math
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from ddf.infra.concurrency.singleflight.redis.types import FlightStatus, Result


@dataclass(frozen=True, slots=True, kw_only=True)
class Polling:
    """Периодически проверяет результат с увеличением интервала.

    Jitter добавляет случайное отклонение, чтобы реплики не создавали синхронные всплески запросов к Redis.
    """

    initial_interval: timedelta = timedelta(milliseconds=10)
    max_interval: timedelta = timedelta(milliseconds=250)

    multiplier: float = 1.5
    jitter: float = 0.2

    def __post_init__(self) -> None:
        if not timedelta() < self.initial_interval <= self.max_interval:
            raise ValueError("Invalid polling interval")

        if not math.isfinite(self.multiplier) or self.multiplier < 1 or not 0 <= self.jitter < 1:
            raise ValueError("Invalid multiplier or jitter")

    async def wait(self, _flight_id: UUID, inspect: Callable[[], Awaitable[Result]]) -> Result:
        """Проверяет результат с ограниченным экспоненциальным интервалом."""

        delay = self.initial_interval.total_seconds()
        maximum = self.max_interval.total_seconds()

        while (result := await inspect()).status == FlightStatus.PENDING:
            factor = random.uniform(1 - self.jitter, 1 + self.jitter)
            await asyncio.sleep(min(maximum, delay * factor))
            delay = min(maximum, delay * self.multiplier)

        return result
