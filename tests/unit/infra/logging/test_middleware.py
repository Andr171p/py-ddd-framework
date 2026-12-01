"""Unit tests for RequestLoggingMiddleware on plain ASGI."""

from __future__ import annotations

from typing import Any

import asyncio
from uuid import UUID

import pytest
from starlette import status
from structlog.contextvars import get_contextvars

from ddf.api.logging import RequestLoggingMiddleware
from ddf.api.logging.middleware import REQUEST_ID_HEADER
from tests.helpers.logging import (
    RecordingSend,
    captured_logs,
    empty_receive,
    http_scope,
    make_status_app,
    ok_app,
    queued_receive,
)


def _is_hex_uuid(value: str) -> bool:
    try:
        UUID(hex=value)
    except ValueError:
        return False
    return len(value) == 32  # noqa: PLR2004


@pytest.mark.asyncio
async def test_websocket_and_lifespan_pass_through_unchanged() -> None:
    seen: list[str] = []

    async def app(scope: dict[str, Any], receive, send) -> None:
        seen.append(scope["type"])
        if scope["type"] == "websocket":
            await send({"type": "websocket.accept"})

    middleware = RequestLoggingMiddleware(app)

    with captured_logs() as logs:
        await middleware({"type": "lifespan"}, empty_receive(), RecordingSend())
        await middleware(
            {"type": "websocket", "path": "/ws", "headers": [], "query_string": b""},
            empty_receive(),
            RecordingSend(),
        )

    assert seen == ["lifespan", "websocket"]
    assert logs == []


@pytest.mark.asyncio
async def test_generates_request_id_when_header_absent() -> None:
    middleware = RequestLoggingMiddleware(ok_app)
    send = RecordingSend()

    with captured_logs() as logs:
        await middleware(http_scope(path="/items"), empty_receive(), send)

    request_id = send.request_id
    assert request_id is not None
    assert _is_hex_uuid(request_id)
    assert logs[-1]["request_id"] == request_id
    assert logs[-1]["event"] == "http.request.finished"


@pytest.mark.asyncio
async def test_ignores_external_request_id_by_default() -> None:
    middleware = RequestLoggingMiddleware(ok_app)
    send = RecordingSend()
    external = "client-provided-id"

    with captured_logs():
        await middleware(
            http_scope(path="/", headers={REQUEST_ID_HEADER: external}),
            empty_receive(),
            send,
        )

    assert send.request_id is not None
    assert send.request_id != external
    assert _is_hex_uuid(send.request_id)


@pytest.mark.asyncio
async def test_preserves_valid_trusted_request_id() -> None:
    trusted = "req-abc_123.OK"
    middleware = RequestLoggingMiddleware(ok_app, trust_request_id=True)
    send = RecordingSend()

    with captured_logs() as logs:
        await middleware(
            http_scope(path="/", headers={REQUEST_ID_HEADER: trusted}),
            empty_receive(),
            send,
        )

    assert send.request_id == trusted
    assert logs[-1]["request_id"] == trusted


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid_id",
    [
        "",
        "bad id with spaces",
        "has/slash",
        "x" * 129,
        "bad@id",
        "id\nwith\nnewlines",
    ],
)
async def test_replaces_invalid_or_too_long_trusted_request_id(invalid_id: str) -> None:
    middleware = RequestLoggingMiddleware(ok_app, trust_request_id=True)
    send = RecordingSend()

    with captured_logs():
        await middleware(
            http_scope(path="/", headers={REQUEST_ID_HEADER: invalid_id}),
            empty_receive(),
            send,
        )

    assert send.request_id is not None
    assert send.request_id != invalid_id
    assert _is_hex_uuid(send.request_id)


@pytest.mark.asyncio
async def test_duplicate_request_id_headers_are_rejected_when_trusted() -> None:
    middleware = RequestLoggingMiddleware(ok_app, trust_request_id=True)
    send = RecordingSend()
    scope = http_scope(path="/")
    scope["headers"] = [
        (b"x-request-id", b"first-id"),
        (b"x-request-id", b"second-id"),
    ]

    with captured_logs():
        await middleware(scope, empty_receive(), send)

    assert send.request_id is not None
    assert send.request_id not in {"first-id", "second-id"}
    assert _is_hex_uuid(send.request_id)


@pytest.mark.asyncio
async def test_request_id_is_returned_in_response_headers_and_scope_state() -> None:
    captured_state: dict[str, Any] = {}

    async def app(scope: dict[str, Any], receive, send) -> None:
        captured_state.update(scope["state"])
        await ok_app(scope, receive, send)

    middleware = RequestLoggingMiddleware(app)
    send = RecordingSend()

    with captured_logs():
        await middleware(http_scope(path="/"), empty_receive(), send)

    assert send.request_id is not None
    assert captured_state["request_id"] == send.request_id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "expected_level"),
    [
        (status.HTTP_200_OK, "info"),
        (status.HTTP_201_CREATED, "info"),
        (status.HTTP_404_NOT_FOUND, "info"),
        (status.HTTP_500_INTERNAL_SERVER_ERROR, "error"),
        (status.HTTP_503_SERVICE_UNAVAILABLE, "error"),
    ],
)
async def test_logs_status_outcomes(status_code: int, expected_level: str) -> None:
    middleware = RequestLoggingMiddleware(make_status_app(status_code))

    with captured_logs() as logs:
        await middleware(http_scope(path="/x"), empty_receive(), RecordingSend())

    access = logs[-1]
    assert access["event"] == "http.request.finished"
    assert access["http_status_code"] == status_code
    assert access["outcome"] == "completed"
    assert access["log_level"] == expected_level
    assert access["duration_ms"] >= 0
    assert access["http_method"] == "GET"


@pytest.mark.asyncio
async def test_unhandled_exception_is_logged_as_failed() -> None:
    async def boom_app(scope, receive, send) -> None:
        raise RuntimeError("boom")

    middleware = RequestLoggingMiddleware(boom_app)

    with captured_logs() as logs, pytest.raises(RuntimeError, match="boom"):
        await middleware(http_scope(path="/boom"), empty_receive(), RecordingSend())

    access = logs[-1]
    assert access["event"] == "http.request.finished"
    assert access["outcome"] == "failed"
    assert access["error_type"] == "RuntimeError"
    assert access["http_status_code"] is None
    assert access["log_level"] == "error"
    assert get_contextvars() == {}


@pytest.mark.asyncio
async def test_exception_after_response_start_keeps_status_and_fails() -> None:
    async def app(scope, receive, send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        raise RuntimeError("after-start")

    middleware = RequestLoggingMiddleware(app)

    with captured_logs() as logs, pytest.raises(RuntimeError, match="after-start"):
        await middleware(http_scope(path="/partial"), empty_receive(), RecordingSend())

    access = logs[-1]
    assert access["outcome"] == "failed"
    assert access["http_status_code"] == status.HTTP_200_OK
    assert access["error_type"] == "RuntimeError"


@pytest.mark.asyncio
async def test_streaming_response_is_not_buffered() -> None:
    send_order: list[str] = []

    async def streaming_app(scope, receive, send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        send_order.append("start-sent")
        await send({"type": "http.response.body", "body": b"one", "more_body": True})
        send_order.append("chunk-1-sent")
        await send({"type": "http.response.body", "body": b"two", "more_body": False})
        send_order.append("chunk-2-sent")

    class OrderRecordingSend(RecordingSend):
        async def __call__(self, message) -> None:
            await super().__call__(message)
            if message["type"] == "http.response.body":
                send_order.append(f"downstream-{message['body'].decode()}")

    middleware = RequestLoggingMiddleware(streaming_app)
    send = OrderRecordingSend()

    with captured_logs() as logs:
        await middleware(http_scope(path="/stream"), empty_receive(), send)

    assert send_order == [
        "start-sent",
        "downstream-one",
        "chunk-1-sent",
        "downstream-two",
        "chunk-2-sent",
    ]
    assert [body["body"] for body in send.bodies] == [b"one", b"two"]
    assert logs[-1]["outcome"] == "completed"


@pytest.mark.asyncio
async def test_client_disconnect_sets_disconnected_outcome() -> None:
    async def app(scope, receive, send) -> None:
        message = await receive()
        assert message["type"] == "http.disconnect"
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [],
            }
        )
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    middleware = RequestLoggingMiddleware(app)

    with captured_logs() as logs:
        await middleware(
            http_scope(path="/disconnect"),
            queued_receive({"type": "http.disconnect"}),
            RecordingSend(),
        )

    assert logs[-1]["outcome"] == "disconnected"
    assert logs[-1]["http_status_code"] == status.HTTP_200_OK


@pytest.mark.asyncio
async def test_pathsend_marks_response_completed() -> None:
    async def app(scope, receive, send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send({"type": "http.response.pathsend", "path": "/tmp/demo.txt"})

    middleware = RequestLoggingMiddleware(app)
    send = RecordingSend()

    with captured_logs() as logs:
        await middleware(http_scope(path="/file"), empty_receive(), send)

    assert any(message["type"] == "http.response.pathsend" for message in send.messages)
    assert logs[-1]["outcome"] == "completed"


@pytest.mark.asyncio
async def test_incomplete_response_is_warned() -> None:
    async def app(scope, receive, send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [],
            }
        )
        # Intentionally omit the terminating body frame.

    middleware = RequestLoggingMiddleware(app)

    with captured_logs() as logs:
        await middleware(http_scope(path="/incomplete"), empty_receive(), RecordingSend())

    access = logs[-1]
    assert access["outcome"] == "incomplete"
    assert access["log_level"] == "warning"


@pytest.mark.asyncio
async def test_task_cancellation_is_logged_and_context_cleared() -> None:
    started = asyncio.Event()

    async def slow_app(scope, receive, send) -> None:
        started.set()
        await asyncio.sleep(60)

    middleware = RequestLoggingMiddleware(slow_app)

    with captured_logs() as logs:
        task = asyncio.create_task(middleware(http_scope(path="/slow"), empty_receive(), RecordingSend()))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    access = logs[-1]
    assert access["outcome"] == "cancelled"
    assert access["log_level"] == "warning"
    assert get_contextvars() == {}


@pytest.mark.asyncio
async def test_context_cleared_after_successful_request() -> None:
    middleware = RequestLoggingMiddleware(ok_app)

    with captured_logs():
        await middleware(http_scope(path="/"), empty_receive(), RecordingSend())

    assert get_contextvars() == {}


@pytest.mark.asyncio
async def test_successful_excluded_paths_are_not_logged() -> None:
    middleware = RequestLoggingMiddleware(ok_app)

    with captured_logs() as logs:
        await middleware(http_scope(path="/health/live"), empty_receive(), RecordingSend())
        await middleware(http_scope(path="/health/ready"), empty_receive(), RecordingSend())
        await middleware(http_scope(path="/metrics"), empty_receive(), RecordingSend())

    assert logs == []


@pytest.mark.asyncio
async def test_failed_excluded_paths_are_logged() -> None:
    middleware = RequestLoggingMiddleware(make_status_app(status.HTTP_503_SERVICE_UNAVAILABLE))

    with captured_logs() as logs:
        await middleware(http_scope(path="/health/live"), empty_receive(), RecordingSend())

    assert len(logs) == 1
    assert logs[0]["http_status_code"] == status.HTTP_503_SERVICE_UNAVAILABLE
    assert logs[0]["outcome"] == "completed"
    assert logs[0]["log_level"] == "error"


@pytest.mark.asyncio
async def test_query_authorization_and_cookies_are_not_logged() -> None:
    middleware = RequestLoggingMiddleware(ok_app)

    with captured_logs() as logs:
        await middleware(
            http_scope(
                path="/items",
                query_string=b"token=super-secret&q=1",
                headers={
                    "authorization": "Bearer secret-token",
                    "cookie": "session=abc",
                    REQUEST_ID_HEADER: "should-be-ignored",
                },
            ),
            empty_receive(),
            RecordingSend(),
        )

    access = logs[-1]
    serialized = repr(access)
    assert "super-secret" not in serialized
    assert "secret-token" not in serialized
    assert "session=abc" not in serialized
    assert "token=" not in serialized
    assert "authorization" not in access
    assert "cookie" not in access
    assert "query_string" not in access
    assert "url" not in access
    assert access["http_method"] == "GET"
