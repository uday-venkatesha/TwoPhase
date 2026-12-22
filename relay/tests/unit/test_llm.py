"""Exercise request fidelity, billing, transient retries and cancellation without paid API calls."""

import asyncio
import json
from pathlib import Path

import httpx2
import pytest
from openai import AsyncOpenAI
from pydantic import ValidationError

from relay.llm.client import FakeLLM, ManagedLLM, OpenAIBackend, retry_delay, text_reply
from relay.llm.config import load_configuration
from relay.llm.types import ModelError, ModelRequest, ToolDefinition, Usage
from relay.observability.tracing import Tracer

PROJECT = Path(__file__).resolve().parents[2]


def request() -> ModelRequest:
    """Supply an ordinary tool request without authentication context."""
    return ModelRequest(
        instructions="Help with the fictional account.",
        items=[{"role": "user", "content": "List my charges"}],
        tools=[
            ToolDefinition(
                name="list_charges",
                description="Read charges",
                parameters={"type": "object", "properties": {}},
            )
        ],
        sequence=0,
    )


def payload(**overrides):
    """Return a complete Responses API shape to the real SDK's HTTP transport."""
    return {
        "id": "resp_test",
        "object": "response",
        "created_at": 1797897600,
        "status": "completed",
        "model": "gpt-6.1-terra",
        "error": None,
        "incomplete_details": None,
        "instructions": None,
        "metadata": {},
        "parallel_tool_calls": False,
        "temperature": None,
        "top_p": None,
        "tool_choice": "auto",
        "tools": [],
        "output": [
            {
                "type": "function_call",
                "id": "fc_test",
                "call_id": "call_test",
                "name": "list_charges",
                "arguments": "{}",
                "status": "completed",
            }
        ],
        "usage": {
            "input_tokens": 100,
            "output_tokens": 20,
            "total_tokens": 120,
            "input_tokens_details": {"cached_tokens": 40, "cache_write_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 5},
        },
        **overrides,
    }


def test_exact_cost_counts_cache_partitions_once() -> None:
    """Verify decimal pricing at nanodollar precision, including explicit cache writes."""
    _, rates = load_configuration(PROJECT)
    usage = Usage(
        input_tokens=100,
        cached_input_tokens=20,
        cache_write_30m_tokens=10,
        cache_write_12h_tokens=10,
        output_tokens=5,
    )
    assert rates.cost(usage) == 60000 + 1000 + 12500 + 25000 + 25000
    assert rates.cost(usage.model_copy(update={"source": "fake"})) == 0
    with pytest.raises(ValidationError):
        Usage(input_tokens=10, cached_input_tokens=11)


@pytest.mark.parametrize("rate", ["nan", "inf", "-1", "0.00001", "broken"])
def test_invalid_price_fails_before_model_use(rate: str) -> None:
    """Reject unrepresentable prices instead of silently rounding or spending unpriced tokens."""
    _, rates = load_configuration(PROJECT)
    with pytest.raises(ValidationError):
        type(rates).model_validate({**rates.model_dump(), "input_usd_per_million": rate})


@pytest.mark.asyncio
async def test_real_sdk_request_and_usage_with_mock_http() -> None:
    """Check actual SDK serialization, transient retries and parsed structured tool calls."""
    models, rates = load_configuration(PROJECT)
    seen, sleeps = [], []
    tracer = Tracer()

    async def sleep(delay):
        sleeps.append(delay)

    async def handler(wire):
        seen.append(json.loads(wire.content))
        if len(seen) == 1:
            return httpx2.Response(
                429, headers={"Retry-After": "2"}, json={"error": {"message": "busy"}}
            )
        return httpx2.Response(200, json=payload())

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        async with AsyncOpenAI(api_key="fake-test-key", http_client=http, max_retries=0) as client:
            managed = ManagedLLM(
                OpenAIBackend(client, models.agent), models.agent, rates, sleep=sleep
            )
            with tracer.run(thread_id="thr_retry", run_id="run_retry", sandbox_id="sbx_retry"):
                result = await managed.generate(request(), tracer=tracer)
    assert len(seen) == 2 and 2.0 in sleeps
    assert "temperature" not in seen[0]
    assert seen[0]["store"] is False and seen[0]["max_output_tokens"] == 4096
    assert seen[0]["include"] == ["reasoning.encrypted_content"]
    assert result.calls[0].name == "list_charges"
    assert result.usage.input_tokens == 100 and result.usage.cached_input_tokens == 40
    assert result.cost_nano_usd == 162000
    attempts = [row for row in tracer.records if row["kind"] == "generation"]
    assert [row["status"] for row in attempts] == ["RetryableModelError", "ok"]
    assert attempts[0]["usage"] is None and attempts[0]["cost_nano_usd"] is None
    assert attempts[1]["cost_nano_usd"] == 162000


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        payload(status="incomplete"),
        payload(usage=None),
        payload(output=[]),
        payload(
            output=[
                {
                    "type": "function_call",
                    "id": "fc_test",
                    "call_id": "call_test",
                    "name": "list_charges",
                    "arguments": "[]",
                    "status": "completed",
                }
            ]
        ),
    ],
)
async def test_unusable_response_cannot_reach_tools(response) -> None:
    """Incomplete output, missing billing and invalid argument objects stop execution."""
    models, _ = load_configuration(PROJECT)
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda request: httpx2.Response(200, json=response))
    ) as http:
        async with AsyncOpenAI(api_key="fake-test-key", http_client=http, max_retries=0) as client:
            with pytest.raises(ModelError):
                await OpenAIBackend(client, models.agent).generate(request())


@pytest.mark.asyncio
async def test_permanent_failure_is_not_retried_or_reflected() -> None:
    """Authentication rejection must not leak the provider payload or waste retry attempts."""
    models, rates = load_configuration(PROJECT)
    calls = []

    def handler(wire):
        calls.append(wire)
        return httpx2.Response(401, json={"error": {"message": "secret-provider-payload"}})

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        async with AsyncOpenAI(api_key="fake-test-key", http_client=http, max_retries=0) as client:
            with pytest.raises(ModelError) as error:
                await ManagedLLM(OpenAIBackend(client, models.agent), models.agent, rates).generate(
                    request()
                )
    assert len(calls) == 1 and "secret-provider-payload" not in str(error.value)


@pytest.mark.asyncio
async def test_fake_uses_persisted_position_and_cancellation_propagates() -> None:
    """A new fake instance continues at its saved index, and cancellation never becomes a retry."""
    models, rates = load_configuration(PROJECT)
    fake = FakeLLM([text_reply("first"), text_reply("second")])
    assert (await fake.generate(request().model_copy(update={"sequence": 1}))).text == "second"
    slow = FakeLLM([text_reply("later")], latency_seconds=5)
    task = asyncio.create_task(ManagedLLM(slow, models.agent, rates).generate(request()))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(slow.requests) == 1


def test_retry_after_parsing_is_bounded() -> None:
    """Accept numeric and dated delays while ignoring malformed header values."""
    assert retry_delay("3") == 3 and retry_delay("999999") == 120
    assert retry_delay("Wed, 21 Oct 2015 07:28:00 GMT") == 0
    assert retry_delay("broken") is None
    assert retry_delay("nan") is None and retry_delay("inf") is None


@pytest.mark.asyncio
async def test_transient_attempts_are_finite_and_oversized_input_never_sends() -> None:
    """Persistent server failure uses the configured attempt count; size rejection spends nothing."""
    models, rates = load_configuration(PROJECT)
    seen = []

    async def no_wait(delay):
        pass

    def handler(wire):
        seen.append(wire)
        return httpx2.Response(503, json={"error": {"message": "unavailable"}})

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        async with AsyncOpenAI(api_key="fake-test-key", http_client=http, max_retries=0) as client:
            managed = ManagedLLM(
                OpenAIBackend(client, models.agent), models.agent, rates, sleep=no_wait
            )
            with pytest.raises(ModelError, match="attempts exhausted"):
                await managed.generate(request())
            assert len(seen) == models.agent.max_attempts
            oversized = request().model_copy(
                update={"instructions": "x" * models.agent.max_input_bytes}
            )
            with pytest.raises(ModelError, match="input size"):
                await managed.generate(oversized)
            assert len(seen) == models.agent.max_attempts
