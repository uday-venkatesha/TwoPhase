"""Load and validate process settings without creating clients or opening connections."""

from pathlib import Path
from typing import Literal

from pydantic import PostgresDsn, RedisDsn, SecretStr, TypeAdapter, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_POSTGRES_URL = TypeAdapter(PostgresDsn)
_REDIS_URL = TypeAdapter(RedisDsn)


class Settings(BaseSettings):
    """Read environment variables before .env; keep connection credentials out of repr."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # The same .env also contains Compose-only variables.
        hide_input_in_errors=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: SecretStr
    redis_url: SecretStr
    internal_service_token: SecretStr | None = None
    api_signing_key: SecretStr | None = None
    project_dir: Path = Path(".")
    embedding_cache_dir: Path = Path(".cache/embeddings")
    openai_api_key: SecretStr | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "http://127.0.0.1:53000"
    trace_dir: Path = Path(".cache/traces")
    mcp_customers_url: str = "http://127.0.0.1:8801/mcp"
    mcp_payments_url: str = "http://127.0.0.1:8802/mcp"
    mcp_policies_url: str = "http://127.0.0.1:8803/mcp"

    @field_validator("openai_api_key", "langfuse_public_key", "langfuse_secret_key", mode="before")
    @classmethod
    def empty_optional_secret(cls, value: object) -> object:
        """Treat blank example settings as absent, never as usable credentials."""
        return None if value == "" else value

    @field_validator("internal_service_token", "api_signing_key", mode="before")
    @classmethod
    def validate_service_token(cls, value: object) -> object:
        """Allow non-server commands without a token, but reject weak configured tokens."""
        if value is None or value == "":
            return None
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if (
            not isinstance(raw, str)
            or not 32 <= len(raw) <= 256
            or not raw.isascii()
            or not raw.isprintable()
            or any(char.isspace() for char in raw)
        ):
            raise ValueError(
                "internal service token must contain 32–256 ASCII characters without spaces"
            )
        return value

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        """Reject invalid PostgreSQL addresses without echoing credentials in the error."""
        try:
            _POSTGRES_URL.validate_python(value.get_secret_value())
        except ValueError:
            raise ValueError("must be a PostgreSQL connection URL") from None
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: SecretStr) -> SecretStr:
        """Reject invalid Redis addresses without echoing credentials in the error."""
        try:
            _REDIS_URL.validate_python(value.get_secret_value())
        except ValueError:
            raise ValueError("must be a Redis connection URL") from None
        return value
