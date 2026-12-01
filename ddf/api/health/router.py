from collections.abc import Sequence

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from ddf.infra.health import HealthCheck, HealthState, HealthStatus, check_health


def create_health_router(checks: Sequence[HealthCheck], state: HealthState) -> APIRouter:
    router = APIRouter(prefix="/health", include_in_schema=False)

    def _response(healthy: bool) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": HealthStatus.UP.value if healthy else HealthStatus.DOWN.value},
        )

    @router.get("/live")
    async def live() -> JSONResponse:
        return _response(True)

    @router.get("/startup")
    async def startup() -> JSONResponse:
        return _response(state.started)

    @router.get("/ready")
    async def ready() -> JSONResponse:
        if not state.ready:
            return _response(False)

        results = await check_health(checks)
        return _response(all(result.status == HealthStatus.UP for result in results))

    return router


__all__ = ["HealthCheck", "HealthState", "create_health_router"]
