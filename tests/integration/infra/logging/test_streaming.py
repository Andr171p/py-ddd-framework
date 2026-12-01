"""Integration tests for streaming, files, and cancellation."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest
import structlog
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, StreamingResponse
from httpx import ASGITransport, AsyncClient
from starlette import status
from structlog.contextvars import get_contextvars

from ddf.api.logging import RequestLoggingMiddleware
from ddf.api.logging.middleware import REQUEST_ID_HEADER
from tests.helpers.logging import RecordingSend, captured_logs, empty_receive, http_scope


def _build_app(
    tmp_path: Path | None = None,
    *,
    started: asyncio.Event | None = None,
) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/stream")
    async def stream() -> StreamingResponse:
        async def body():
            yield b"chunk-1:"
            await asyncio.sleep(0.01)
            structlog.get_logger().info("stream.midpoint")
            yield b"chunk-2"

        return StreamingResponse(body(), media_type="text/plain")

    @app.get("/stream-error")
    async def stream_error() -> StreamingResponse:
        async def body():
            yield b"partial"
            raise RuntimeError("stream-boom")

        return StreamingResponse(body(), media_type="text/plain")

    @app.get("/slow")
    async def slow(request: Request) -> dict[str, str]:
        if started is not None:
            started.set()
        await asyncio.sleep(60)
        return {"request_id": request.state.request_id}

    if tmp_path is not None:
        file_path = tmp_path / "demo.txt"
        file_path.write_text("file-payload", encoding="utf-8")

        @app.get("/file")
        async def file_endpoint() -> FileResponse:
            return FileResponse(file_path, media_type="text/plain", filename="demo.txt")

    return app


@pytest.mark.asyncio
async def test_streaming_response_without_buffering() -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            async with client.stream("GET", "/stream") as response:
                assert response.status_code == status.HTTP_200_OK
                request_id = response.headers[REQUEST_ID_HEADER]
                chunks = [chunk async for chunk in response.aiter_bytes()]

    assert b"".join(chunks) == b"chunk-1:chunk-2"

    midpoint = next(entry for entry in logs if entry.get("event") == "stream.midpoint")
    access = next(entry for entry in logs if entry.get("event") == "http.request.finished")

    assert midpoint["request_id"] == request_id
    assert access["request_id"] == request_id
    assert access["outcome"] == "completed"
    assert access["http_route"] == "/stream"
    assert access["http_status_code"] == status.HTTP_200_OK


@pytest.mark.asyncio
async def test_exception_after_response_started_on_stream() -> None:
    app = _build_app()

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with pytest.raises((RuntimeError, httpx.HTTPError)):
                async with client.stream("GET", "/stream-error") as response:
                    assert response.status_code == status.HTTP_200_OK
                    async for _ in response.aiter_bytes():
                        pass

    access = next(entry for entry in logs if entry.get("event") == "http.request.finished")
    assert access["outcome"] == "failed"
    assert access["error_type"] == "RuntimeError"
    assert access["http_status_code"] == status.HTTP_200_OK
    assert get_contextvars() == {}


@pytest.mark.asyncio
async def test_file_response(tmp_path: Path) -> None:
    app = _build_app(tmp_path)

    with captured_logs() as logs:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/file")

    assert response.status_code == status.HTTP_200_OK
    assert response.text == "file-payload"
    assert REQUEST_ID_HEADER in response.headers

    access = logs[-1]
    assert access["event"] == "http.request.finished"
    assert access["outcome"] == "completed"
    assert access["http_route"] == "/file"
    assert access["http_status_code"] == status.HTTP_200_OK


@pytest.mark.asyncio
async def test_asyncio_task_cancellation_clears_context() -> None:
    started = asyncio.Event()
    app = _build_app(started=started)
    # Call through the already-wrapped FastAPI ASGI app.
    asgi_app = app

    with captured_logs() as logs:
        task = asyncio.create_task(asgi_app(http_scope(path="/slow"), empty_receive(), RecordingSend()))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    access = logs[-1]
    assert access["outcome"] == "cancelled"
    assert access["log_level"] == "warning"
    assert get_contextvars() == {}
