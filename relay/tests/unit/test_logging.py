"""Verify emitted JSON, including exception rendering and async context isolation."""

import asyncio
import io
import json
import logging
from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
import structlog
from pydantic import SecretStr
from structlog.contextvars import bound_contextvars, clear_contextvars

from relay.config import Settings
from relay.observability.logging import configure_logging


@pytest.fixture
def log_stream() -> Iterator[io.StringIO]:
    """Capture real rendered logs and restore process-wide logging after each test."""
    root = logging.getLogger()
    previous_handlers, previous_level = root.handlers[:], root.level
    previous_config = structlog.get_config()
    stream = io.StringIO()
    settings = Settings(
        _env_file=None,
        database_url=SecretStr("postgresql://relay:db-only-secret@localhost/relay"),
        redis_url=SecretStr("redis://:redis-only-secret@localhost/0"),
        log_level="INFO",
        internal_service_token=SecretStr("local-service-test-secret-32-characters"),
        openai_api_key=SecretStr("provider-private-example"),
        langfuse_secret_key=SecretStr("tracing-private-example"),
    )
    clear_contextvars()
    configure_logging(settings, stream=stream, sensitive_values=("bare-provider-secret",))
    try:
        yield stream
    finally:
        clear_contextvars()
        root.handlers = previous_handlers
        root.setLevel(previous_level)
        structlog.configure(**previous_config)


def test_model_and_tracing_credentials_are_redacted(log_stream):
    """Even bare configured credentials are removed before JSON rendering."""
    structlog.get_logger().info("provider-private-example tracing-private-example")
    assert "provider-private-example" not in log_stream.getvalue()
    assert "tracing-private-example" not in log_stream.getvalue()


def test_json_has_utc_time_and_correlation(log_stream: io.StringIO) -> None:
    """Keep each log parseable with all correlation fields even outside a request."""
    logger = structlog.get_logger()
    logger.debug("hidden")
    logger.info("startup")
    with bound_contextvars(request_id="req_one", thread_id="thr_one", run_id="run_one"):
        logger.info("processing", amount_cents=24000)
    rows = [json.loads(line) for line in log_stream.getvalue().splitlines()]
    assert len(rows) == 2
    assert rows[0]["request_id"] is None
    assert rows[0]["thread_id"] is None
    assert rows[0]["run_id"] is None
    assert rows[1]["request_id"] == "req_one"
    assert rows[1]["thread_id"] == "thr_one"
    assert rows[1]["run_id"] == "run_one"
    assert rows[1]["amount_cents"] == 24000
    assert rows[1]["level"] == "info"
    assert datetime.fromisoformat(rows[1]["timestamp"]).utcoffset() == timedelta(0)


@pytest.mark.parametrize("card", ["4111111111111111", "4111 1111 1111 1111", "4111-1111-1111-1111"])
def test_redacts_card_numbers_in_messages_and_nested_values(
    log_stream: io.StringIO, card: str
) -> None:
    """Strip common card formats while preserving useful non-sensitive event data."""
    payload = {"items": [{"note": f"card {card}", "amount_cents": 24000}]}
    structlog.get_logger().info(f"received {card}", payload=payload, card=4111111111111111)
    raw = log_stream.getvalue()
    row = json.loads(raw)
    assert card not in raw
    assert "4111111111111111" not in raw
    assert row["event"] == "received [REDACTED]"
    assert row["card"] == "[REDACTED]"
    assert row["payload"]["items"][0]["amount_cents"] == 24000
    assert payload["items"][0]["note"] == f"card {card}"


def test_redacts_credentials_and_secret_wrappers(log_stream: io.StringIO) -> None:
    """Cover keys, headers, URLs, known bare secrets and common inline credentials."""
    structlog.get_logger().info(
        "db-only-secret redis-only-secret bare-provider-secret local-service-test-secret-32-characters "
        "Bearer bearer-value sk-proj-provider-key password='quoted password' "
        "https://name:url-password@example.com?token=query-secret",
        payload={
            "API_KEY": "key-value",
            "Authorization": "auth-value",
            "refresh_token": "refresh-value",
            "cookie": "cookie-value",
        },
        wrapped=SecretStr("wrapped-value"),
        token_count=42,
        idempotency_key="thr_one:refund:ch_one",
    )
    raw = log_stream.getvalue()
    for secret in (
        "local-service-test-secret-32-characters",
        "db-only-secret",
        "redis-only-secret",
        "bare-provider-secret",
        "bearer-value",
        "sk-proj-provider-key",
        "quoted password",
        "url-password",
        "query-secret",
        "key-value",
        "auth-value",
        "refresh-value",
        "cookie-value",
        "wrapped-value",
    ):
        assert secret not in raw
    row = json.loads(raw)
    assert row["token_count"] == 42
    assert row["idempotency_key"] == "thr_one:refund:ch_one"
    assert set(row["payload"].values()) == {"[REDACTED]"}


@pytest.mark.parametrize("stdlib", [False, True])
def test_redacts_formatted_exceptions(log_stream: io.StringIO, stdlib: bool) -> None:
    """Ensure traceback text passes through redaction for both logging entry points."""
    try:
        raise ValueError("card 4111111111111111; password=exception-secret")
    except ValueError:
        if stdlib:
            logging.getLogger("dependency").exception("failed", extra={"api_key": "extra-secret"})
        else:
            structlog.get_logger().exception("failed", api_key="extra-secret")
    raw = log_stream.getvalue()
    assert "4111111111111111" not in raw
    assert "exception-secret" not in raw
    assert "extra-secret" not in raw
    row = json.loads(raw)
    assert "ValueError" in row["exception"]
    assert row["api_key"] == "[REDACTED]"
    assert row["request_id"] is None


def test_stdlib_interpolation_is_redacted(log_stream: io.StringIO) -> None:
    """Sanitize values after the standard logging library interpolates its message."""
    logging.getLogger("dependency").warning("card %s", "4111111111111111")
    assert json.loads(log_stream.getvalue())["event"] == "card [REDACTED]"


def test_unknown_objects_and_cycles_do_not_leak_or_crash(log_stream: io.StringIO) -> None:
    """Avoid arbitrary object repr and bound traversal of self-referencing payloads."""

    class SensitiveObject:
        def __repr__(self) -> str:
            return "hidden-object-secret"

    cycle: list[object] = []
    cycle.append(cycle)
    structlog.get_logger().info("payload", unknown=SensitiveObject(), cycle=cycle)
    raw = log_stream.getvalue()
    assert "hidden-object-secret" not in raw
    assert json.loads(raw)["unknown"] == "[UNSUPPORTED VALUE]"


@pytest.mark.asyncio
async def test_concurrent_requests_keep_separate_context(log_stream: io.StringIO) -> None:
    """Overlapping tasks retain their own IDs and restore the outer context on exit."""

    async def work(number: int) -> None:
        with bound_contextvars(
            request_id=f"req_{number}", thread_id=f"thr_{number}", run_id=f"run_{number}"
        ):
            await asyncio.sleep(0)
            structlog.get_logger().info("working", task=number)

    await asyncio.gather(*(work(number) for number in range(10)))
    structlog.get_logger().info("after")
    rows = [json.loads(line) for line in log_stream.getvalue().splitlines()]
    assert len(rows) == 11
    for row in rows[:-1]:
        number = row["task"]
        assert row["request_id"] == f"req_{number}"
        assert row["thread_id"] == f"thr_{number}"
        assert row["run_id"] == f"run_{number}"
    assert rows[-1]["request_id"] is None
    assert rows[-1]["thread_id"] is None
    assert rows[-1]["run_id"] is None
