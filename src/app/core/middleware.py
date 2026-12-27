"""Pure ASGI middlewares for request correlation IDs and security headers."""

from __future__ import annotations

import re
import time
from uuid import uuid4

import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = structlog.get_logger(__name__)

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._\-]{1,128}$")
_REQUEST_ID_HEADER = b"x-request-id"

SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
)


def _extract_or_create_request_id(scope: Scope) -> str:
    for header_name, header_value in scope.get("headers", []):
        if isinstance(header_name, bytes) and header_name.lower() == _REQUEST_ID_HEADER:
            if not isinstance(header_value, bytes):
                break
            try:
                candidate = header_value.decode("ascii").strip()
            except UnicodeDecodeError:
                break
            if _SAFE_REQUEST_ID_RE.match(candidate):
                return candidate
            break
    return uuid4().hex


class RequestIDMiddleware:
    """Attach a validated `X-Request-ID`, bind log context, and emit access logs."""

    def __init__(self, app: ASGIApp, *, slow_request_threshold_ms: float | None = None) -> None:
        self.app = app
        self.slow_request_threshold_ms = slow_request_threshold_ms

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _extract_or_create_request_id(scope)
        state = scope.setdefault("state", {})
        state["request_id"] = request_id

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        start = time.perf_counter()
        status_code: int | None = None

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            fields = {
                "method": scope.get("method", ""),
                "path": scope.get("path", ""),
                "status_code": status_code if status_code is not None else 500,
                "duration_ms": duration_ms,
            }
            logger.info("http_request", **fields)
            threshold = self.slow_request_threshold_ms
            if threshold and duration_ms >= threshold:
                logger.warning("slow_http_request", threshold_ms=threshold, **fields)
            structlog.contextvars.clear_contextvars()


class SecurityHeadersMiddleware:
    """Add baseline defensive HTTP security headers to every HTTP response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS:
                    headers.setdefault(name, value)
            await send(message)

        await self.app(scope, receive, send_with_security_headers)
