"""Bound HTTP input and attach safe request diagnostics without logging credentials or bodies."""

import asyncio
import re
import time
from urllib.parse import urlsplit
from uuid import uuid4

import structlog
from fastapi import FastAPI
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from structlog.contextvars import bound_contextvars

from relay.api.config import APISettings
from relay.api.errors import APIError, error_response
from relay.api.rate_limit import Bucket

log = structlog.get_logger(__name__)
MAX_BODY_BYTES = 128 * 1024


class Boundary:
    """Apply one request boundary to normal responses, errors and streaming responses."""

    def __init__(self, app: ASGIApp, *, settings: APISettings, gateway: FastAPI) -> None:
        """Keep lifespan resources on the application; this wrapper opens no connections."""
        self.app, self.settings, self.gateway = app, settings, gateway

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Read a bounded body, use the real socket peer for limits, and redact failures."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        supplied_id = headers.get("x-request-id", "")
        request_id = (
            supplied_id if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", supplied_id) else uuid4().hex
        )
        scope.setdefault("state", {})["request_id"] = request_id
        started, status, response_started = time.monotonic(), 500, False

        async def reply(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started, status = True, message["status"]
                response_headers = MutableHeaders(scope=message)
                response_headers["X-Request-ID"] = request_id
                response_headers["Cache-Control"] = "no-store"
                response_headers["X-Content-Type-Options"] = "nosniff"
                origin = headers.get("origin")
                if origin in self.settings.api_allowed_origins:
                    # Admission errors occur outside CORS's inner response path too.
                    response_headers["Access-Control-Allow-Origin"] = origin
                    response_headers["Access-Control-Expose-Headers"] = "Retry-After, X-Request-ID"
                    response_headers.add_vary_header("Origin")
            await send(message)

        with bound_contextvars(request_id=request_id):
            try:
                try:
                    host = urlsplit("//" + headers.get("host", "")).hostname
                except ValueError:
                    host = None
                if len(headers.getlist("host")) != 1 or host not in self.settings.api_allowed_hosts:
                    raise APIError(400, "invalid_host", "Unrecognized request host")
                length = headers.get("content-length")
                if length is not None and (not length.isdecimal() or len(length) > 12):
                    raise APIError(400, "invalid_length", "Invalid request length")
                if length is not None and int(length) > MAX_BODY_BYTES:
                    raise APIError(413, "body_too_large", "Request body exceeds 128 KiB")
                if scope["path"] not in ("/healthz", "/readyz"):
                    peer = scope.get("client")
                    ip = peer[0] if peer else "unknown"
                    buckets = [
                        Bucket(
                            "ip:" + ip, self.settings.api_ip_per_minute, self.settings.api_ip_burst
                        )
                    ]
                    if scope["path"] == "/api/sandboxes" and scope["method"] == "POST":
                        buckets.append(
                            Bucket(
                                "sandbox:" + ip,
                                self.settings.api_sandbox_per_minute,
                                self.settings.api_sandbox_burst,
                            )
                        )
                    await self.gateway.state.limiter.check(*buckets)
                body = bytearray()
                async with asyncio.timeout(5):
                    while True:
                        part = await receive()
                        if part["type"] == "http.disconnect":
                            return
                        body.extend(part.get("body", b""))
                        if len(body) > MAX_BODY_BYTES:
                            raise APIError(413, "body_too_large", "Request body exceeds 128 KiB")
                        if not part.get("more_body", False):
                            break
                consumed = False

                async def bounded_receive() -> Message:
                    nonlocal consumed
                    if not consumed:
                        consumed = True
                        return {"type": "http.request", "body": bytes(body), "more_body": False}
                    return await receive()

                await self.app(scope, bounded_receive, reply)
            except APIError as exc:
                if not response_started:
                    await error_response(exc, request_id)(scope, receive, reply)
            except TimeoutError:
                if not response_started:
                    await error_response(
                        APIError(408, "request_timeout", "Request input timed out"), request_id
                    )(scope, receive, reply)
            except Exception as exc:
                log.error("api.request.failed", error_type=type(exc).__name__)
                if not response_started:
                    await error_response(
                        APIError(500, "internal_error", "The request could not be completed"),
                        request_id,
                    )(scope, receive, reply)
            finally:
                log.info(
                    "api.request",
                    method=scope["method"],
                    status=status,
                    duration_ms=round((time.monotonic() - started) * 1000),
                )
