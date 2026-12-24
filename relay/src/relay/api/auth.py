"""Issue expiring demo credentials and bind every authenticated request to current database identity."""

from datetime import UTC, datetime
from typing import Literal

import jwt
from pydantic import Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.api.config import APISettings
from relay.api.errors import APIError
from relay.db.models import Sandbox, User
from relay.domain.types import CustomerScope
from relay.llm.types import Contract

ISSUER = "relay-demo"
AUDIENCE = "relay-api"


class Principal(Contract):
    """Accept only the exact claims minted by the gateway."""

    sub: str = Field(pattern=r"^usr_[a-z0-9_]+$", max_length=100)
    sandbox_id: str = Field(pattern=r"^sbx_[a-z0-9_]+$", max_length=100)
    customer_id: str | None = Field(pattern=r"^cus_[a-z0-9_]+$", max_length=100)
    role: Literal["customer", "approver", "supervisor", "admin"]
    iss: Literal["relay-demo"]
    aud: Literal["relay-api"]
    iat: int
    nbf: int
    exp: int

    def require(self, *roles: str) -> None:
        """Reject the wrong role before attempting any resource lookup."""
        if self.role not in roles:
            raise APIError(403, "forbidden", "This role cannot perform that operation")

    def customer_scope(self) -> CustomerScope:
        """Derive identity from verified claims, never from a request body or model."""
        self.require("customer")
        assert self.customer_id is not None
        return CustomerScope(
            sandbox_id=self.sandbox_id, customer_id=self.customer_id, actor_id=self.sub
        )


class Tokens:
    """Use the established JWT library with fixed validation settings."""

    def __init__(self, settings: APISettings) -> None:
        """Require a configured signing key without making one at process startup."""
        if settings.api_signing_key is None:
            raise ValueError("API_SIGNING_KEY is required; run make setup")
        self.key = settings.api_signing_key.get_secret_value()
        self.lifetime = settings.api_token_seconds

    def issue(self, user: User, sandbox: Sandbox) -> str:
        """Sign only stored identities, with expiry bounded by sandbox lifetime."""
        now = int(datetime.now(UTC).timestamp())
        if (
            sandbox.is_template
            or sandbox.expires_at is None
            or user.sandbox_id != sandbox.sandbox_id
        ):
            raise ValueError("Demo tokens require an owned expiring sandbox")
        expiry = min(now + self.lifetime, int(sandbox.expires_at.timestamp()))
        if expiry <= now:
            raise APIError(401, "expired", "The demo session has expired")
        claims = Principal.model_validate(
            {
                "sub": user.id,
                "sandbox_id": sandbox.sandbox_id,
                "customer_id": user.customer_id,
                "role": user.role,
                "iss": ISSUER,
                "aud": AUDIENCE,
                "iat": now,
                "nbf": now,
                "exp": expiry,
            }
        )
        return jwt.encode(claims.model_dump(), self.key, algorithm="HS256")

    def decode(self, token: str) -> Principal:
        """Verify signature, issuer, audience and required timestamps before using any identity."""
        try:
            if not 1 <= len(token) <= 4096:
                raise ValueError("Invalid token size")
            value = jwt.decode(
                token,
                self.key,
                algorithms=["HS256"],
                issuer=ISSUER,
                audience=AUDIENCE,
                options={
                    "require": ["sub", "sandbox_id", "role", "iss", "aud", "iat", "nbf", "exp"]
                },
            )
            principal = Principal.model_validate(value)
            if (principal.role == "customer") != (principal.customer_id is not None):
                raise ValueError("Inconsistent identity")
            return principal
        except (jwt.PyJWTError, ValidationError, ValueError):
            raise APIError(
                401, "unauthorized", "A valid, unexpired bearer token is required"
            ) from None


async def current_identity(factory: async_sessionmaker[AsyncSession], principal: Principal) -> None:
    """Apply current roles and sandbox expiry even to a previously issued valid token."""
    async with factory() as session:
        sandbox = await session.get(Sandbox, principal.sandbox_id)
        user = await session.get(User, (principal.sandbox_id, principal.sub))
        now = datetime.now(UTC)
        if (
            sandbox is None
            or sandbox.is_template
            or sandbox.expires_at is None
            or sandbox.expires_at <= now
            or principal.exp <= int(now.timestamp())
            or user is None
            or (user.role, user.customer_id) != (principal.role, principal.customer_id)
        ):
            raise APIError(401, "unauthorized", "This demo session is no longer valid")
