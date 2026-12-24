"""Create the local demo API with lifespan-owned database, Redis and background resources."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from redis.asyncio import Redis
from sqlalchemy import text
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse, Response
from structlog.contextvars import get_contextvars

from relay.agent.tools import ToolCatalog
from relay.api.config import APISettings
from relay.api.errors import APIError, error_response
from relay.api.middleware import Boundary
from relay.api.rate_limit import RateLimiter
from relay.api.routers import admin, approvals, auth, public, runs, sandboxes, threads
from relay.api.runtime import Runtime
from relay.api.schemas import ErrorView
from relay.api.service import GatewayService
from relay.db.session import create_engine, session_factory
from relay.domain.errors import DomainError


class JSONCORS(CORSMiddleware):
    """Retain standard CORS behavior with the same JSON envelope for rejected preflight."""

    def preflight_response(self, request_headers: Headers) -> Response:
        """Do not echo an invalid origin or request headers in an error body."""
        response = super().preflight_response(request_headers)
        if response.status_code == 400:
            result = error_response(
                APIError(400, "cors_rejected", "This cross-origin request is not allowed"),
                str(get_contextvars().get("request_id", "unavailable")),
            )
            for name, value in response.headers.items():
                if name.startswith("access-control-") or name == "vary":
                    result.headers[name] = value
            return result
        return response


def create_app(settings: APISettings | None = None) -> FastAPI:
    """Construct the application without opening network resources until lifespan starts."""
    settings = settings or APISettings()
    if settings.app_env == "production":
        raise ValueError("This demo API is not enabled for production deployment")
    if settings.api_signing_key is None or settings.internal_service_token is None:
        raise ValueError("API and internal service keys are required; run make setup")
    if settings.api_backend == "openai" and settings.openai_api_key is None:
        raise ValueError("API_BACKEND=openai requires OPENAI_API_KEY")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings)
        redis = Redis.from_url(
            settings.redis_url.get_secret_value(), socket_connect_timeout=2, socket_timeout=2
        )
        factory = session_factory(engine)
        app.state.service = GatewayService(settings, factory)
        app.state.runtime = Runtime(settings, factory)
        app.state.limiter = RateLimiter(redis, settings.api_rate_namespace)
        try:
            yield
        finally:
            await app.state.runtime.close()
            await redis.aclose()
            await engine.dispose()

    app = FastAPI(
        title="Relay demo API",
        version="0.9.0",
        description="Private fictional sandboxes, full-mode support runs and human review. Background execution is local to this API process.",
        lifespan=lifespan,
        responses={
            status: {"model": ErrorView}
            for status in (400, 401, 403, 404, 409, 413, 422, 429, 500, 503)
        },
    )

    @app.exception_handler(APIError)
    async def api_error(request: Request, exc: APIError) -> JSONResponse:
        return error_response(exc, request.state.request_id)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(
            APIError(422, "invalid_input", "Request fields do not match the API contract"),
            request.state.request_id,
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        response = error_response(
            APIError(exc.status_code, "http_error", "Request route or method is unavailable"),
            request.state.request_id,
        )
        if exc.headers and "Allow" in exc.headers:
            response.headers["Allow"] = exc.headers["Allow"]
        return response

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        status = (
            404 if exc.code == "not_found" else 403 if exc.code == "reviewer_forbidden" else 409
        )
        return error_response(
            APIError(
                status,
                "domain_conflict",
                "The requested operation is unavailable in the current state",
            ),
            request.state.request_id,
        )

    @app.get("/healthz", tags=["health"])
    async def health() -> dict[str, str]:
        """Check that this process can serve a request."""
        return {"status": "ok"}

    @app.get("/readyz", tags=["health"])
    async def ready() -> dict[str, str]:
        """Check database, admission storage and the three authenticated private tool servers."""
        try:
            async with asyncio.timeout(5):
                async with app.state.service.factory() as session:
                    await session.execute(text("SELECT 1"))
                await app.state.limiter.redis.ping()
                async with ToolCatalog(settings, timeout_seconds=3):
                    pass
        except Exception:
            raise APIError(
                503, "not_ready", "A required dependency is unavailable", retry_after=1
            ) from None
        return {"status": "ready"}

    for module in (auth, sandboxes, threads, runs, approvals, admin, public):
        app.include_router(module.router)
    app.add_middleware(
        JSONCORS,
        allow_origins=settings.api_allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "Last-Event-ID",
            "X-Request-ID",
        ],
        expose_headers=["Retry-After", "X-Request-ID"],
    )
    app.add_middleware(Boundary, settings=settings, gateway=app)
    return app
