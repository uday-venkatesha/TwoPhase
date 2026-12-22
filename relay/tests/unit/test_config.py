"""Exercise settings from an isolated process environment and temporary .env files."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from relay.config import Settings


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Prevent a developer's environment or .env from influencing the tests."""
    monkeypatch.chdir(tmp_path)
    for name in (
        "APP_ENV",
        "LOG_LEVEL",
        "DATABASE_URL",
        "REDIS_URL",
        "OPENAI_API_KEY",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)


def set_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    """Supply fake connection strings; no test opens a network connection."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://relay:fake-password@localhost/relay")
    monkeypatch.setenv("REDIS_URL", "redis://:fake-redis-password@localhost:6379/0")


def test_loads_environment_and_hides_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Read typed settings while keeping their normal representations safe to inspect."""
    set_connections(monkeypatch)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    settings = Settings()
    assert settings.app_env == "test"
    assert settings.log_level == "DEBUG"
    assert "fake-password" in settings.database_url.get_secret_value()
    for rendered in (repr(settings), str(settings), settings.model_dump_json()):
        assert "fake-password" not in rendered
        assert "fake-redis-password" not in rendered


def test_environment_overrides_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Let deployment variables override local defaults and accept Compose-only entries."""
    (tmp_path / ".env").write_text(
        "DATABASE_URL=postgresql://relay:fake@localhost/relay\n"
        "REDIS_URL=redis://localhost:6379/0\n"
        "LOG_LEVEL=DEBUG\n"
        "POSTGRES_PASSWORD=fake\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    settings = Settings()
    assert settings.log_level == "WARNING"
    assert settings.redis_url.get_secret_value() == "redis://localhost:6379/0"


def test_optional_provider_credentials_allow_blanks_and_hide_secrets(monkeypatch):
    """The copied example works without paid services; configured secrets remain secret wrappers."""
    set_connections(monkeypatch)
    for name in ("OPENAI_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.setenv(name, "")
    settings = Settings()
    assert (
        settings.openai_api_key
        is settings.langfuse_public_key
        is settings.langfuse_secret_key
        is None
    )
    monkeypatch.setenv("OPENAI_API_KEY", "provider-private-example")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "tracing-private-example")
    settings = Settings()
    for representation in (str(settings), repr(settings), settings.model_dump_json()):
        assert "provider-private-example" not in representation
        assert "tracing-private-example" not in representation


def test_missing_connections_fail_clearly() -> None:
    """Require explicit connections rather than silently connecting to an unintended server."""
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert {error["loc"] for error in exc.value.errors()} == {("database_url",), ("redis_url",)}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("APP_ENV", "prodution"),
        ("LOG_LEVEL", "LOUD"),
        ("DATABASE_URL", "https://relay:private-password@example.com"),
        ("REDIS_URL", "https://relay:private-password@example.com"),
    ],
)
def test_invalid_settings_fail_without_echoing_input(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    """Reject typos and wrong connection schemes without exposing the rejected input."""
    set_connections(monkeypatch)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert name.lower() in str(exc.value)
    assert value not in str(exc.value)
    assert "private-password" not in str(exc.value)
