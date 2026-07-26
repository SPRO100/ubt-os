"""ASGI middleware for trace IDs, security headers, and bounded bodies."""
from __future__ import annotations

import re
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ubt_os.core.logging_config import set_request_id

_TRACE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _request_trace_id(scope: Scope) -> str:
    candidate = Headers(scope=scope).get("X-Request-Id", "")
    if _TRACE_ID_RE.fullmatch(candidate):
        return candidate
    return str(uuid.uuid4())


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, *, hsts_enabled: bool = False) -> None:
        self.app = app
        self.hsts_enabled = hsts_enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        trace_id = _request_trace_id(scope)
        scope.setdefault("state", {})["trace_id"] = trace_id
        set_request_id(trace_id)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Request-Id"] = trace_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Permissions-Policy"] = (
                    "camera=(), microphone=(), geolocation=(), "
                    "payment=(), usb=()"
                )
                headers["Content-Security-Policy"] = (
                    "default-src 'none'; frame-ancestors 'none'; "
                    "base-uri 'none'; form-action 'none'"
                )
                if self.hsts_enabled:
                    headers["Strict-Transport-Security"] = (
                        "max-age=31536000"
                    )
                headers["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_headers)


class RequestBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        trace_id = scope.get("state", {}).get("trace_id", "unknown")
        response = JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": "request_too_large",
                    "message": "Request body too large",
                    "trace_id": trace_id,
                    "details": [{"max_bytes": self.max_bytes}],
                }
            },
            headers={"Connection": "close"},
        )
        await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        raw_length = headers.get("Content-Length")
        if raw_length:
            try:
                if int(raw_length) > self.max_bytes:
                    await self._reject(scope, receive, send)
                    return
            except ValueError:
                response = JSONResponse(
                    status_code=400,
                    content={
                        "error": {
                            "code": "invalid_content_length",
                            "message": "Invalid Content-Length",
                            "trace_id": scope.get("state", {}).get("trace_id", "unknown"),
                        }
                    },
                )
                await response(scope, receive, send)
                return

        buffered: list[Message] = []
        total = 0
        more_body = True
        while more_body:
            message = await receive()
            buffered.append(message)
            if message["type"] == "http.disconnect":
                break
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > self.max_bytes:
                    await self._reject(scope, receive, send)
                    return
                more_body = bool(message.get("more_body", False))

        async def replay_receive() -> Message:
            if buffered:
                return buffered.pop(0)
            return {"type": "http.request", "body": b"", "more_body": False}

        await self.app(scope, replay_receive, send)
