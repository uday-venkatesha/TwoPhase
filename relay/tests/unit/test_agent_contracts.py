"""Ensure model-visible schemas omit caller-owned context and traces omit payloads."""

import json
from pathlib import Path

import pytest

from relay.agent.tools import HIDDEN_FIELDS, public_schema
from relay.llm.types import Usage
from relay.mcp_servers.contracts import RefundInput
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
