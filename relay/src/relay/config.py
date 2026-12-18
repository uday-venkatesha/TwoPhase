"""Load and validate process settings without creating clients or opening connections."""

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
