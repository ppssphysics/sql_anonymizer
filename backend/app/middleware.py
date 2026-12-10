"""ASGI middleware: access log, security headers and the last-resort error handler.

The access log records method, path, status and timing only: never bodies, query strings,
headers or SQL. Unhandled exceptions are logged by class name only, because exception
messages and tracebacks can contain SQL.
"""

from __future__ import annotations

import json
import logging
import time

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

access_log = logging.getLogger("sqlanon.access")
error_log = logging.getLogger("sqlanon.error")

SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"cache-control", b"no-store"),
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    # The API serves JSON and file downloads only: nothing may execute or be framed.
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
)

_INTERNAL_ERROR = json.dumps(
    {"error": {"code": "internal_error", "message": "Unexpected error."}}
).encode()

def _too_large_body(max_bytes: int) -> bytes:
    mb = max_bytes / (1024 * 1024)
    return json.dumps(
        {"error": {"code": "too_large", "message": f"The upload is too large (limit {mb:.0f} MB)."}}
    ).encode()


# When rejecting an oversized upload, read and discard the rest of the body first (up to this
# many times the limit): a proxy or browser still sending would otherwise see the connection
# close mid-upload and report a network error (or, behind Next.js, a 500) instead of our 413.
_DRAIN_FACTOR = 8


async def _drain(receive: Receive, budget: int) -> None:
    while budget > 0:
        message = await receive()
        if message["type"] != "http.request":
            return
        budget -= len(message.get("body", b""))
        if not message.get("more_body", False):
            return


def _declared_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", []):
        if name.lower() == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


class AccessLogAndHeadersMiddleware:
    """Outermost middleware: access log, security headers, upload limit, last-resort errors.

    Upload limit: a declared Content-Length over ``max_body_bytes`` is answered 413 before
    anything reads the body. Otherwise the streamed bytes are counted (the header can be absent
    or wrong) and an HTTP 413 exception is raised while the body is being read; FastAPI passes
    it to the handler in errors.py, which answers in the API's JSON error shape.
    """

    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        t0 = time.perf_counter()
        status = 500
        started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                names = {h[0].lower() for h in SECURITY_HEADERS}
                headers = [h for h in message.get("headers", []) if h[0].lower() not in names]
                message = {**message, "headers": headers + list(SECURITY_HEADERS)}
            await send(message)

        try:
            declared = _declared_length(scope)
            if declared is not None and declared > self.max_body_bytes:
                if declared <= self.max_body_bytes * _DRAIN_FACTOR:
                    await _drain(receive, declared)
                await send_wrapper(
                    {
                        "type": "http.response.start",
                        "status": 413,
                        "headers": [(b"content-type", b"application/json"), (b"connection", b"close")],
                    }
                )
                await send_wrapper(
                    {"type": "http.response.body", "body": _too_large_body(self.max_body_bytes)}
                )
                return
            await self.app(scope, self._counting(receive), send_wrapper)
        except Exception as exc:  # noqa: BLE001 - last-resort handler, see module docstring
            error_log.error(
                "Unhandled %s on %s %s", type(exc).__name__, scope.get("method"), scope.get("path")
            )
            if not started:
                await send_wrapper(
                    {
                        "type": "http.response.start",
                        "status": 500,
                        "headers": [(b"content-type", b"application/json")],
                    }
                )
                await send_wrapper({"type": "http.response.body", "body": _INTERNAL_ERROR})
            # Not re-raised: the server's own handler would log the traceback.
        finally:
            ms = (time.perf_counter() - t0) * 1000
            access_log.info("%s %s %s %.1fms", scope.get("method"), scope.get("path"), status, ms)

    def _counting(self, receive: Receive) -> Receive:
        seen = 0
        limit = self.max_body_bytes

        async def counted() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    if message.get("more_body", False):
                        await _drain(receive, limit * (_DRAIN_FACTOR - 1))
                    raise HTTPException(status_code=413)
            return message

        return counted
