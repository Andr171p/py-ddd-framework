"""Integration tests for request logging with a real FastAPI app."""

from __future__ import annotations

from uuid import UUID

import pytest
import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient
from starlette import status

from ddf.api.logging import RequestLoggingMiddleware
from ddf.api.logging.middleware import DEFAULT_EXCLUDED_PATHS, REQUEST_ID_HEADER
from tests.helpers.logging import captured_logs


def _is_hex_uuid(value: str) -> bool:
    try:
        UUID(hex=value)
    except ValueError:
        return False
    return len(value) == 32  # noqa: PLR2004


def _build_app(*, trust_request_id: bool = False) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware, trust_request_id=trust_request_id)

    @app.get("/assets/{asset_id}")
    async def get_asset(request: Request, asset_id: str) -> dict[str, str]:
        structlog.get_logger().info("asset.retrieved", asset_id=asset_id)
        return {"request_id": request.state.request_id, "asset_id": asset_id}

    @app.get("/ok")
    async def ok() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/not-found-handled")
    async def not_found_handled() -> JSONResponse:
        return JSONResponse({"detail": "missing"}, status_code=status.HTTP_404_NOT_FOUND)

    @app.get("/server-error-handled")
    async def server_error_handled() -> JSONResponse:
        return JSONResponse({"detail": "failed"}, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("unhandled")

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/health/ready")
    async def ready() -> JSONResponse:
        return JSONResponse({"status": "not-ready"}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE)

    @app.get("/secure")
    async def secure() -> dict[str, str]:
        return {"status": "ok"}

    return app


@pytest.mark.asyncio
async def test_request_logging() -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/assets/123")

    assert response.status_code == status.HTTP_200_OK

    request_id = response.headers[REQUEST_ID_HEADER]
    assert response.json()["request_id"] == request_id
    assert _is_hex_uuid(request_id)

    assert logs[0]["event"] == "asset.retrieved"
    assert logs[0]["request_id"] == request_id
    assert logs[0]["asset_id"] == "123"

    access_log = logs[-1]
    assert access_log["event"] == "http.request.finished"
    assert access_log["request_id"] == request_id
    assert access_log["http_method"] == "GET"
    assert access_log["http_route"] == "/assets/{asset_id}"
    assert access_log["http_status_code"] == status.HTTP_200_OK
    assert access_log["outcome"] == "completed"
    assert access_log["duration_ms"] >= 0


@pytest.mark.asyncio
async def test_generates_request_id_and_ignores_external_by_default() -> None:
    app = _build_app()

    with captured_logs():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/ok", headers={REQUEST_ID_HEADER: "external-id"})

    request_id = response.headers[REQUEST_ID_HEADER]
    assert request_id != "external-id"
    assert _is_hex_uuid(request_id)
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_trusted_request_id_is_preserved() -> None:
    app = _build_app(trust_request_id=True)
    trusted = "trusted-req_1"

    with captured_logs():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/ok", headers={REQUEST_ID_HEADER: trusted})

    assert response.headers[REQUEST_ID_HEADER] == trusted


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "status_code", "level"),
    [
        ("/ok", status.HTTP_200_OK, "info"),
        ("/not-found-handled", status.HTTP_404_NOT_FOUND, "info"),
        ("/server-error-handled", status.HTTP_500_INTERNAL_SERVER_ERROR, "error"),
    ],
)
async def test_successful_and_error_status_codes(path: str, status_code: int, level: str) -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(path)

    assert response.status_code == status_code
    access = logs[-1]
    assert access["http_status_code"] == status_code
    assert access["outcome"] == "completed"
    assert access["log_level"] == level
    assert access["http_route"] == path


@pytest.mark.asyncio
async def test_unhandled_exception_returns_500_and_logs_failure() -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            response = await client.get("/boom")

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    access = next(entry for entry in logs if entry.get("event") == "http.request.finished")
    assert access["outcome"] == "failed"
    assert access["error_type"] == "RuntimeError"
    assert access["http_status_code"] is None
    assert access["log_level"] == "error"


@pytest.mark.asyncio
async def test_successful_health_checks_are_excluded() -> None:
    app = _build_app()
    assert "/health/live" in DEFAULT_EXCLUDED_PATHS

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/health/live")

    assert response.status_code == status.HTTP_200_OK
    assert logs == []


@pytest.mark.asyncio
async def test_health_check_errors_are_logged() -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/health/ready")

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert len(logs) == 1
    assert logs[0]["event"] == "http.request.finished"
    assert logs[0]["http_status_code"] == status.HTTP_503_SERVICE_UNAVAILABLE
    assert logs[0]["http_route"] == "/health/ready"


@pytest.mark.asyncio
async def test_sensitive_request_data_is_not_logged() -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(
                "/secure?password=hunter2&token=abc",
                headers={
                    "Authorization": "Bearer top-secret",
                    "Cookie": "session=cookie-value",
                },
            )

    assert response.status_code == status.HTTP_200_OK
    access = logs[-1]
    serialized = repr(access)

    assert "hunter2" not in serialized
    assert "token=abc" not in serialized
    assert "top-secret" not in serialized
    assert "cookie-value" not in serialized
    assert "password" not in serialized
    assert access["http_route"] == "/secure"
    assert "query_string" not in access
    assert "url" not in access
    assert "authorization" not in {key.lower() for key in access}
    assert "cookie" not in {key.lower() for key in access}
