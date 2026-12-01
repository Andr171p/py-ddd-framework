import asyncio
import re
import time
from collections.abc import Collection
from uuid import uuid4

import structlog
from fastapi import status
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from structlog.contextvars import bind_contextvars, clear_contextvars

logger = structlog.get_logger("ddf.http.access")

REQUEST_ID_HEADER = "X-Request-ID"

_REQUEST_ID_PATTERN = re.compile(r"[a-zA-Z0-9._-]{1,128}")

DEFAULT_EXCLUDED_PATHS = frozenset({"/health/live", "/health/ready", "/health/startup", "/metrics"})


def _log_request(
    *,
    route: str | None,
    status_code: int | None,
    duration_ms: float,
    outcome: str,
    error_type: str | None,
) -> None:
    fields = {
        "http_route": route,
        "http_status_code": status_code,
        "duration_ms": round(duration_ms, 3),
        "outcome": outcome,
    }

    if error_type is not None:
        fields["error_type"] = error_type

    if (
            outcome == "failed"
            or (status_code is not None and status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR)
    ):
        logger.error("http.request.finished", **fields)

    elif outcome in {"cancelled", "incomplete"}:
        logger.warning("http.request.finished", **fields)

    else:
        logger.info("http.request.finished", **fields)


class RequestLoggingMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        excluded_paths: Collection[str] = DEFAULT_EXCLUDED_PATHS,
        trust_request_id: bool = False,
    ) -> None:
        self._app = app
        self._excluded_paths = frozenset(excluded_paths)
        self._trust_request_id = trust_request_id

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:  # noqa: C901, PLR0915
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        request_id = self._resolve_request_id(scope)
        scope.setdefault("state", {})["request_id"] = request_id

        clear_contextvars()
        bind_contextvars(request_id=request_id, http_method=scope["method"])

        started_at = time.perf_counter()

        status_code: int | None = None
        response_completed = False
        client_disconnected = False
        error_type: str | None = None
        outcome = "completed"

        async def receive_wrapper() -> Message:
            nonlocal client_disconnected

            message = await receive()

            if message["type"] == "http.disconnect" and not response_completed:
                client_disconnected = True

            return message

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_completed

            message_type = message["type"]

            if message_type == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id

                await send(message)
                status_code = message["status"]

            elif message_type == "http.response.body":
                await send(message)

                if not message.get("more_body", False):
                    response_completed = True

            elif message_type == "http.response.pathsend":
                await send(message)
                response_completed = True

            else:
                await send(message)

        # noinspection PyUnreachableCode
        try:
            await self._app(scope, receive_wrapper, send_wrapper)

            if client_disconnected:
                outcome = "disconnected"
            elif not response_completed:
                outcome = "incomplete"

        except asyncio.CancelledError:
            outcome = "cancelled"
            raise

        except Exception as exc:
            outcome = "failed"
            error_type = type(exc).__name__
            raise

        finally:
            try:
                duration_ms = (time.perf_counter() - started_at) * 1_000
                route = getattr(scope.get("route"), "path", None)

                excluded = (
                    scope["path"] in self._excluded_paths
                    and outcome == "completed"
                    and status_code is not None
                    and status.HTTP_200_OK <= status_code < status.HTTP_300_MULTIPLE_CHOICES
                )

                if not excluded:
                    _log_request(
                        route=route,
                        status_code=status_code,
                        duration_ms=duration_ms,
                        outcome=outcome,
                        error_type=error_type,
                    )

            finally:
                clear_contextvars()

    def _resolve_request_id(self, scope: Scope) -> str:
        if self._trust_request_id:
            values = Headers(scope=scope).getlist(REQUEST_ID_HEADER)

            if len(values) == 1 and _REQUEST_ID_PATTERN.fullmatch(values[0]):
                return values[0]

        return uuid4().hex


__all__ = ["RequestLoggingMiddleware"]
