"""Resolve verified identities and resource limits before route services run."""

import re
from typing import Annotated, cast

from fastapi import Depends, Header, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from relay.api.auth import Principal, current_identity
from relay.api.errors import APIError
from relay.api.rate_limit import Bucket, RateLimiter
from relay.api.runtime import Runtime
from relay.api.service import GatewayService

bearer = HTTPBearer(auto_error=False)


def service(request: Request) -> GatewayService:
    """Use the lifespan-owned service instead of creating a pool per request."""
    return cast(GatewayService, request.app.state.service)


def runtime(request: Request) -> Runtime:
    """Schedule only after the calling service's database transaction commits."""
    return cast(Runtime, request.app.state.runtime)


def limiter(request: Request) -> RateLimiter:
    """Return the shared Redis admission client."""
    return cast(RateLimiter, request.app.state.limiter)


async def identity(
    request: Request,
    credential: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> Principal:
    """Reject absent, ambiguous or expired credentials before any resource lookup."""
    if credential is None or len(request.headers.getlist("authorization")) != 1:
        raise APIError(401, "unauthorized", "A valid bearer token is required")
    svc = service(request)
    actor = svc.tokens.decode(credential.credentials)
    await current_identity(svc.factory, actor)
    settings = svc.settings
    await limiter(request).check(
        Bucket(
            f"user:{actor.sandbox_id}:{actor.sub}",
            settings.api_user_per_minute,
            settings.api_user_burst,
        )
    )
    return actor


async def message_identity(
    request: Request, actor: Annotated[Principal, Depends(identity)]
) -> Principal:
    """Apply the narrower model-work limit in addition to ordinary authenticated traffic."""
    actor.require("customer")
    settings = service(request).settings
    await limiter(request).check(
        Bucket(
            f"message:{actor.sandbox_id}:{actor.sub}",
            settings.api_message_per_minute,
            settings.api_message_burst,
        )
    )
    return actor


def idempotency_key(value: Annotated[str | None, Header(alias="Idempotency-Key")] = None) -> str:
    """Require a bounded opaque request handle, separate from chat and identity."""
    if value is None or re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value) is None:
        raise APIError(
            422,
            "invalid_idempotency_key",
            "Idempotency-Key must contain 1–100 letters, digits, underscores or hyphens",
        )
    return value


Actor = Annotated[Principal, Depends(identity)]
MessageActor = Annotated[Principal, Depends(message_identity)]
Key = Annotated[str, Depends(idempotency_key)]
