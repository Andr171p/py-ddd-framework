"""Shared helpers for logging middleware tests."""

from __future__ import annotations

from typing import Any

from collections.abc import Callable, Mapping, MutableMapping
from contextlib import contextmanager

import structlog
from structlog.contextvars import clear_contextvars, merge_contextvars
from structlog.testing import capture_logs

from ddf.api.logging.middleware import REQUEST_ID_HEADER

Receive = Callable[[], Any]
Send = Callable[[MutableMapping[str, Any]], Any]


def configure_structlog_for_tests() -> None:
    """Reset structlog so ``capture_logs`` can inject temporary processors.

    ``cache_logger_on_first_use`` must stay disabled: otherwise loggers bound
    before the capture context keep the production processor chain.
    """

    clear_contextvars()
    structlog.configure(
        processors=[
            merge_contextvars,
            # Renderer keeps PrintLogger usable outside capture_logs().
            structlog.processors.KeyValueRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(0),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )


@contextmanager
def captured_logs():
    with capture_logs(processors=[merge_contextvars]) as logs:
        yield logs


def http_scope(
    *,
    method: str = "GET",
    path: str = "/",
    headers: Mapping[str, str] | None = None,
    query_string: bytes = b"",
) -> dict[str, Any]:
    encoded_headers: list[tuple[bytes, bytes]] = []
    if headers:
        for name, value in headers.items():
            encoded_headers.append((name.lower().encode("latin-1"), value.encode("latin-1")))

    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": query_string,
        "headers": encoded_headers,
        "client": ("127.0.0.1", 123),
        "server": ("test", 80),
        "state": {},
    }


def empty_receive() -> Receive:
    async def receive() -> dict[str, Any]:
        return {"type": "http.disconnect"}

    return receive


def queued_receive(*messages: Mapping[str, Any]) -> Receive:
    queue = list(messages)

    async def receive() -> dict[str, Any]:
        if not queue:
            return {"type": "http.disconnect"}
        return dict(queue.pop(0))

    return receive


class RecordingSend:
    def __init__(self) -> None:
        self.messages: list[MutableMapping[str, Any]] = []

    async def __call__(self, message: MutableMapping[str, Any]) -> None:
        self.messages.append(dict(message))

    @property
    def started(self) -> MutableMapping[str, Any] | None:
        for message in self.messages:
            if message["type"] == "http.response.start":
                return message
        return None

    @property
    def bodies(self) -> list[MutableMapping[str, Any]]:
        return [message for message in self.messages if message["type"] == "http.response.body"]

    def header(self, name: str) -> str | None:
        started = self.started
        if started is None:
            return None

        needle = name.lower().encode("latin-1")
        for key, value in started.get("headers", []):
            if key.lower() == needle:
                return value.decode("latin-1")
        return None

    @property
    def request_id(self) -> str | None:
        return self.header(REQUEST_ID_HEADER)


async def ok_app(scope: MutableMapping[str, Any], receive: Receive, send: Send) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"text/plain")],
        }
    )
    await send({"type": "http.response.body", "body": b"ok", "more_body": False})


def make_status_app(status_code: int):
    async def app(scope: MutableMapping[str, Any], receive: Receive, send: Send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    return app
