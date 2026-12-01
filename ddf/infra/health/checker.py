import asyncio
import time
from collections.abc import Sequence

from .types import HealthCheck, HealthCheckResult, HealthStatus


async def check_health(checks: Sequence[HealthCheck] = ()) -> tuple[HealthCheckResult, ...]:
    results = await asyncio.gather(*(_execute(check) for check in checks))
    return tuple(results)


async def _execute(check: HealthCheck) -> HealthCheckResult:
    started_at = time.perf_counter()

    # noinspection PyBroadException
    try:
        async with asyncio.timeout(check.timeout):
            await check.probe()

        status = HealthStatus.UP

    except Exception:
        status = HealthStatus.DOWN

    return HealthCheckResult(
        name=check.name,
        status=status,
        duration=time.perf_counter() - started_at,
    )


__all__ = ["check_health"]
