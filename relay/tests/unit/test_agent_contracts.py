"""Ensure model-visible schemas omit caller-owned context and traces omit payloads."""

import json
from pathlib import Path

import pytest
from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy.engine import make_url

from relay.agent.tools import HIDDEN_FIELDS, public_schema
from relay.llm.types import Usage
from relay.mcp_servers.contracts import RefundInput
from relay.observability.setup import initialize
from relay.observability.tracing import Tracer


def test_public_schema_preserves_business_fields_without_identity() -> None:
    """Strip identity and retry keys from both schema sections without modifying the source."""
    original = RefundInput.model_json_schema()
    public = public_schema(original)
    assert not HIDDEN_FIELDS.intersection(public["properties"])
    assert not HIDDEN_FIELDS.intersection(public["required"])
    assert HIDDEN_FIELDS.issubset(original["properties"])
    assert "amount_cents" in public["properties"] and public["additionalProperties"] is False


@pytest.mark.asyncio
async def test_local_trace_contains_parentage_and_accounting_without_exception_text(
    tmp_path: Path,
) -> None:
    """Trace failures and exact usage without retaining secret-bearing error payloads."""
    tracer = Tracer(directory=tmp_path)
    with (
        pytest.raises(ValueError),
        tracer.run(thread_id="thr_test", run_id="run_test", sandbox_id="sbx_test"),
    ):
        with tracer.span("node.agent"):
            with tracer.span("llm.generate", kind="generation", model="test-model") as span:
                span.usage = Usage(input_tokens=10, output_tokens=5)
                span.cost_nano_usd = 35000
                raise ValueError("private-exception-payload")
    await tracer.flush()
    text = next(tmp_path.glob("*.jsonl")).read_text()
    assert "private-exception-payload" not in text
    rows = [json.loads(line) for line in text.splitlines()]
    assert len(rows) == 3 and rows[0]["parent_id"] == rows[1]["span_id"]
    assert rows[0]["cost_nano_usd"] == 35000
    assert rows[0]["usage"]["input_tokens"] == 10
    assert all(row["status"] == "ValueError" for row in rows)
    assert next(tmp_path.glob("*.jsonl")).stat().st_mode & 0o777 == 0o600


@pytest.mark.asyncio
async def test_real_langfuse_sdk_exports_parentage_usage_and_sanitized_errors() -> None:
    """Exercise the pinned SDK through a real OTel exporter, without a network service."""
    exporter = InMemorySpanExporter()
    client = Langfuse(
        public_key="test-sdk-export-contract",
        secret_key="test-only",
        tracer_provider=TracerProvider(),
        span_exporter=exporter,
    )
    tracer = Tracer(client)
    try:
        with tracer.run(thread_id="thr_sdk", run_id="run_sdk", sandbox_id="sbx_sdk"):
            with tracer.span("node.agent"):
                with tracer.span("llm.attempt", kind="generation", model="contract-model") as span:
                    span.usage = Usage(input_tokens=10, output_tokens=5)
                    span.cost_nano_usd = 35000
            with pytest.raises(ValueError), tracer.span("tool.failed", kind="tool"):
                raise ValueError("secret-exception-text")
        await tracer.flush()
        spans = {span.name: span for span in exporter.get_finished_spans()}
        assert len(spans) == 4
        assert spans["llm.attempt"].parent.span_id == spans["node.agent"].context.span_id
        assert spans["node.agent"].parent.span_id == spans["agent.run"].context.span_id
        assert format(spans["agent.run"].context.trace_id, "032x") == Langfuse.create_trace_id(
            seed="run_sdk"
        )
        attributes = dict(spans["llm.attempt"].attributes)
        assert attributes["langfuse.observation.model.name"] == "contract-model"
        assert json.loads(attributes["langfuse.observation.usage_details"]) == {
            "input": 10,
            "output": 5,
        }
        assert json.loads(attributes["langfuse.observation.cost_details"]) == {"total": 0.000035}
        assert "secret-exception-text" not in str([span.to_json() for span in spans.values()])
    finally:
        await tracer.close()


def test_local_stack_credentials_are_private_and_stable(tmp_path: Path) -> None:
    """A second setup preserves the credentials already stored in persistent service volumes."""
    path = tmp_path / ".env.observability"
    assert initialize(path)
    contents = path.read_bytes()
    values = dict(line.split("=", 1) for line in contents.decode().splitlines() if "=" in line)
    assert make_url(values["LF_DATABASE_URL"]).password == values["LF_POSTGRES_PASSWORD"]
    assert b"LANGFUSE_SECRET_KEY=sk-lf-" in contents
    assert path.stat().st_mode & 0o777 == 0o600
    assert not initialize(path)
    assert path.read_bytes() == contents
