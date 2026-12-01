"""Integration tests for request context isolation."""

from __future__ import annotations

import asyncio

import pytest
import structlog
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from starlette import status
from structlog.contextvars import get_contextvars

from ddf.api.logging import RequestLoggingMiddleware
from ddf.api.logging.middleware import REQUEST_ID_HEADER
from tests.helpers.logging import captured_logs


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/echo/{name}")
    async def echo(name: str, request: Request) -> dict[str, str]:
        await asyncio.sleep(0.05)
        structlog.get_logger().info("echo.handled", name=name)
        return {
            "name": name,
            "request_id": request.state.request_id,
            "context_request_id": get_contextvars().get("request_id", ""),
        }

    @app.get("/boom")
    async def boom() -> None:
        structlog.get_logger().info("before.boom")
        raise RuntimeError("boom")

    @app.get("/ok")
    async def ok(request: Request) -> dict[str, str]:
        structlog.get_logger().info("app.layer")
        return {"request_id": request.state.request_id}

    return app


@pytest.mark.asyncio
async def test_concurrent_requests_do_not_mix_contextvars() -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first, second = await asyncio.gather(
                client.get("/echo/alpha"),
                client.get("/echo/beta"),
            )

    assert first.status_code == status.HTTP_200_OK
    assert second.status_code == status.HTTP_200_OK

    first_id = first.headers[REQUEST_ID_HEADER]
    second_id = second.headers[REQUEST_ID_HEADER]
    assert first_id != second_id

    assert first.json()["request_id"] == first_id
    assert first.json()["context_request_id"] == first_id
    assert second.json()["request_id"] == second_id
    assert second.json()["context_request_id"] == second_id

    app_logs = [entry for entry in logs if entry.get("event") == "echo.handled"]
    by_name = {entry["name"]: entry for entry in app_logs}
    assert set(by_name) == {"alpha", "beta"}
    assert by_name["alpha"]["request_id"] == first_id
    assert by_name["beta"]["request_id"] == second_id


@pytest.mark.asyncio
async def test_context_cleared_after_successful_request() -> None:
    app = _build_app()

    with captured_logs():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/ok")

    assert response.status_code == status.HTTP_200_OK
    assert get_contextvars() == {}


@pytest.mark.asyncio
async def test_context_cleared_after_exception() -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            response = await client.get("/boom")

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert get_contextvars() == {}

    before = next(entry for entry in logs if entry.get("event") == "before.boom")
    access = next(entry for entry in logs if entry.get("event") == "http.request.finished")
    assert before["request_id"] == access["request_id"]
    assert access["outcome"] == "failed"
    assert access["error_type"] == "RuntimeError"


@pytest.mark.asyncio
async def test_application_layer_logs_contain_request_id() -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/ok")

    request_id = response.headers[REQUEST_ID_HEADER]
    app_log = next(entry for entry in logs if entry.get("event") == "app.layer")
    access_log = next(entry for entry in logs if entry.get("event") == "http.request.finished")

    assert app_log["request_id"] == request_id
    assert access_log["request_id"] == request_id
    assert response.json()["request_id"] == request_id
