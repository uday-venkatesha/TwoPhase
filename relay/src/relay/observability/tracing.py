"""Trace every run, node and call without exporting chat text or credentials."""

import asyncio
import json
import os
import time
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from langfuse import Langfuse
from langfuse._client.span import LangfuseObservationWrapper
from langfuse.types import TraceContext

from relay.config import Settings
from relay.llm.types import Usage

type SpanKind = Literal["span", "generation", "tool"]


@dataclass
class Observation:
    """Collect operational facts; model and tool payloads are intentionally absent."""

    name: str
    kind: SpanKind
    trace_id: str
    span_id: str
    parent_id: str | None
    started_at: str
    duration_ms: int = 0
    status: str = "ok"
    model: str | None = None
    usage: Usage | None = None
    cost_nano_usd: int | None = None


class Tracer:
    """Keep local evidence and optionally export the same spans through the Langfuse SDK."""

    def __init__(self, client: Langfuse | None = None, directory: Path | None = None) -> None:
        """Own the SDK lifecycle; local traces work without credentials or a tracing server."""
        self.client, self.directory = client, directory
        self.records: list[dict[str, object]] = []
        self._written = 0
        self._parent: ContextVar[str | None] = ContextVar("relay_trace_parent", default=None)
        self._context: ContextVar[dict[str, str] | None] = ContextVar(
            "relay_trace_context", default=None
        )

    @contextmanager
    def run(self, *, thread_id: str, run_id: str, sandbox_id: str) -> Iterator[Observation]:
        """Create a deterministic trace identifier so a resumed run remains connected."""
        context = {
            "thread_id": thread_id,
            "run_id": run_id,
            "sandbox_id": sandbox_id,
            "trace_id": Langfuse.create_trace_id(seed=run_id),
        }
        token = self._context.set(context)
        try:
            with self.span("agent.run") as observation:
                yield observation
        finally:
            self._context.reset(token)

    @contextmanager
    def span(
        self, name: str, *, kind: SpanKind = "span", model: str | None = None
    ) -> Iterator[Observation]:
        """Track parentage and timing while recording only the error class on failures."""
        context = self._context.get() or {}
        parent = self._parent.get()
        record = Observation(
            name=name,
            kind=kind,
            trace_id=context.get("trace_id", uuid4().hex),
            span_id=uuid4().hex[:16],
            parent_id=parent,
            started_at=datetime.now(UTC).isoformat(),
            model=model,
        )
        started = time.monotonic_ns()
        token = self._parent.set(record.span_id)
        sdk_context: AbstractContextManager[LangfuseObservationWrapper] | None = None
        trace_context: TraceContext | None = (
            {"trace_id": record.trace_id} if parent is None else None
        )
        if self.client:
            if kind == "generation":
                sdk_context = self.client.start_as_current_observation(
                    name=name, as_type="generation", metadata=context, trace_context=trace_context
                )
            elif kind == "tool":
                sdk_context = self.client.start_as_current_observation(
                    name=name, as_type="tool", metadata=context, trace_context=trace_context
                )
            else:
                sdk_context = self.client.start_as_current_observation(
                    name=name, as_type="span", metadata=context, trace_context=trace_context
                )
        sdk_span = sdk_context.__enter__() if sdk_context else None
        try:
            yield record
        except BaseException as exc:
            record.status = type(exc).__name__
            raise
        finally:
            record.duration_ms = (time.monotonic_ns() - started) // 1000000
            self.records.append(
                {
                    **context,
                    "trace_id": record.trace_id,
                    "span_id": record.span_id,
                    "parent_id": parent,
                    "name": name,
                    "kind": kind,
                    "model": model,
                    "started_at": record.started_at,
                    "duration_ms": record.duration_ms,
                    "status": record.status,
                    "usage": record.usage.model_dump() if record.usage else None,
                    "cost_nano_usd": record.cost_nano_usd,
                }
            )
            try:
                if sdk_span is not None:
                    metadata = {
                        **context,
                        "cost_nano_usd": str(record.cost_nano_usd),
                        "usage_source": record.usage.source if record.usage else "unavailable",
                    }
                    sdk_span.update(
                        metadata=metadata,
                        level="DEFAULT" if record.status == "ok" else "ERROR",
                        status_message=record.status,
                    )
                    if (
                        kind == "generation"
                        and record.usage is not None
                        and record.cost_nano_usd is not None
                    ):
                        sdk_span.update(
                            model=model,
                            usage_details={
                                "input": record.usage.input_tokens,
                                "output": record.usage.output_tokens,
                            },
                            # Langfuse's display API requires USD floats; our ledger stays integer.
                            cost_details={"total": record.cost_nano_usd / 1000000000},
                        )
            finally:
                if sdk_context is not None:
                    # Do not let the SDK auto-capture raw exception payloads or local variables.
                    sdk_context.__exit__(None, None, None)
                self._parent.reset(token)

    async def flush(self) -> None:
        """Write private local evidence and flush background SDK exports off the event loop."""
        pending = self.records[self._written :]
        if self.directory and pending:
            directory = self.directory

            def write() -> None:
                directory.mkdir(parents=True, exist_ok=True)
                for record in pending:
                    path = directory / f"{record['trace_id']}.jsonl"
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as stream:
                        os.fchmod(stream.fileno(), 0o600)
                        stream.write(json.dumps(record) + "\n")

            await asyncio.to_thread(write)
        self._written = len(self.records)
        if self.client:
            await asyncio.to_thread(self.client.flush)

    async def close(self) -> None:
        """Flush and stop exporter threads during graceful CLI shutdown."""
        await self.flush()
        if self.client:
            await asyncio.to_thread(self.client.shutdown)


def create_tracer(settings: Settings) -> Tracer:
    """Enable remote tracing only with a complete explicitly configured credential pair."""
    if bool(settings.langfuse_public_key) != bool(settings.langfuse_secret_key):
        raise ValueError("Configure both LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY")
    client = None
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key.get_secret_value(),
            base_url=settings.langfuse_base_url,
            environment=settings.app_env,
            timeout=10,
            flush_at=1,
        )
    return Tracer(client, settings.trace_dir)
