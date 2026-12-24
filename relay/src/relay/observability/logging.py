"""Render correlated JSON logs after removing credentials and card-like numbers."""

import logging
import re
import sys
from collections.abc import Mapping
from typing import TextIO
from urllib.parse import unquote, urlsplit

import structlog
from pydantic import SecretBytes, SecretStr
from structlog.typing import EventDict, Processor

from relay.config import Settings

_REDACTED = "[REDACTED]"
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_BEARER = re.compile(r"\bBearer\s+[^\s,;\"']+", re.IGNORECASE)
_API_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]+")
_URL_CREDENTIALS = re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^\s/@]+@", re.IGNORECASE)
_ASSIGNMENT = re.compile(
    r"\b(password|passwd|api[_-]?key|access[_-]?token|refresh[_-]?token|secret|token)"
    r"(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&]+)",
    re.IGNORECASE,
)
_SENSITIVE_SUFFIXES = (
    "password",
    "passwd",
    "secret",
    "token",
    "apikey",
    "authorization",
    "cookie",
    "databaseurl",
    "redisurl",
    "dsn",
    "privatekey",
    "encryptionkey",
)


def _sensitive_key(key: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    return normalized.endswith(_SENSITIVE_SUFFIXES)


class _Redactor:
    """Sanitize the final event, including formatted tracebacks, before JSON encoding."""

    def __init__(self, secrets: tuple[str, ...]) -> None:
        # Longest first prevents a partial match from leaving a credential suffix.
        self.secrets = tuple(sorted({value for value in secrets if value}, key=len, reverse=True))

    def _text(self, value: str) -> str:
        for secret in self.secrets:
            value = value.replace(secret, _REDACTED)
        value = _URL_CREDENTIALS.sub(r"\1[REDACTED]@", value)
        value = _BEARER.sub("Bearer [REDACTED]", value)
        value = _API_KEY.sub(_REDACTED, value)
        value = _ASSIGNMENT.sub(r"\1\2[REDACTED]", value)
        return _CARD.sub(_REDACTED, value)

    def _value(self, value: object, depth: int = 0) -> object:
        if depth > 12:
            # Bound work for deeply nested values and self-referencing containers.
            return _REDACTED
        if isinstance(value, (SecretStr, SecretBytes)):
            return _REDACTED
        if isinstance(value, str):
            return self._text(value)
        if isinstance(value, bytes):
            return self._text(value.decode("utf-8", errors="replace"))
        if isinstance(value, Mapping):
            return {
                self._text(str(key)): (
                    _REDACTED if _sensitive_key(str(key)) else self._value(item, depth + 1)
                )
                for key, item in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self._value(item, depth + 1) for item in value]
        if value is None or isinstance(value, (bool, int, float)):
            # Some callers supply card numbers as integers rather than strings.
            if (
                isinstance(value, int)
                and not isinstance(value, bool)
                and _CARD.fullmatch(str(value))
            ):
                return _REDACTED
            return value
        # Do not invoke arbitrary repr methods, which can expose object internals.
        return "[UNSUPPORTED VALUE]"

    def __call__(self, logger: object, method_name: str, event_dict: EventDict) -> EventDict:
        """Return a sanitized copy so logging never mutates the caller's payload."""
        return {
            self._text(key): _REDACTED if _sensitive_key(key) else self._value(value)
            for key, value in event_dict.items()
        }


def _correlation_fields(logger: object, method_name: str, event_dict: EventDict) -> EventDict:
    for field in ("request_id", "thread_id", "run_id"):
        event_dict.setdefault(field, None)
    return event_dict


def configure_logging(
    settings: Settings,
    *,
    stream: TextIO | None = None,
    sensitive_values: tuple[str, ...] = (),
) -> None:
    """Configure application and standard-library logs once at process startup.

    Bind request, thread and run IDs with structlog.contextvars.bound_contextvars
    around each unit of work. Extra secrets introduced in later phases must be
    passed in sensitive_values, so their bare values are also removed from text.
    """
    secrets = list(sensitive_values)
    for secret in (
        settings.internal_service_token,
        settings.api_signing_key,
        settings.openai_api_key,
        settings.langfuse_secret_key,
    ):
        if secret is not None:
            secrets.append(secret.get_secret_value())
    for connection in (settings.database_url, settings.redis_url):
        raw = connection.get_secret_value()
        secrets.append(raw)
        password = urlsplit(raw).password
        if password:
            secrets.extend((password, unquote(password)))

    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        _correlation_fields,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]
    handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=[structlog.stdlib.ExtraAdder(), *shared],
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                _Redactor(tuple(secrets)),
                structlog.processors.JSONRenderer(),
            ],
        )
    )
    logging.basicConfig(handlers=[handler], level=settings.log_level, force=True)
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *shared,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
