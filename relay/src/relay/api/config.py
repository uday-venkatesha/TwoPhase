"""Bound the local demo gateway without changing graph or provider policy."""

from typing import Literal

from pydantic import Field

from relay.config import Settings


class APISettings(Settings):
    """Use explicit demo settings; production deployment remains a later phase."""

    api_backend: Literal["fake", "openai"] = "fake"
    api_token_seconds: int = Field(default=3600, ge=60, le=86400)
    api_allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    api_allowed_hosts: list[str] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1", "testserver"]
    )
    api_rate_namespace: str = Field(default="relay:api", pattern=r"^[a-zA-Z0-9:_-]{1,100}$")
    api_ip_per_minute: int = Field(default=180, ge=1, le=10000)
    api_ip_burst: int = Field(default=60, ge=1, le=1000)
    api_user_per_minute: int = Field(default=120, ge=1, le=10000)
    api_user_burst: int = Field(default=30, ge=1, le=1000)
    api_message_per_minute: int = Field(default=6, ge=1, le=1000)
    api_message_burst: int = Field(default=3, ge=1, le=100)
    api_sandbox_per_minute: int = Field(default=1, ge=1, le=100)
    api_sandbox_burst: int = Field(default=3, ge=1, le=100)
    api_background_concurrency: int = Field(default=4, ge=1, le=20)
    api_max_runs_per_sandbox: int = Field(default=50, ge=1, le=10000)
    api_poll_seconds: float = Field(default=0.25, ge=0.05, le=5)
