from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum

type HealthProbe = Callable[[], Awaitable[None]]


class HealthStatus(StrEnum):
    UP = "up"
    DOWN = "down"


@dataclass(frozen=True, slots=True)
class HealthCheck:
    name: str
    probe: HealthProbe
    timeout: float = 1.0


@dataclass(frozen=True, slots=True)
class HealthCheckResult:
    name: str
    status: HealthStatus
    duration: float


__all__ = ["HealthCheck", "HealthCheckResult", "HealthProbe", "HealthStatus"]
