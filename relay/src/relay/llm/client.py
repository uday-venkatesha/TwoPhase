"""One async model boundary for OpenAI and deterministic, free scripted responses."""

import asyncio
import json
import math
import random
import time
from collections.abc import Awaitable, Callable, Sequence
from contextlib import nullcontext
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Protocol, cast

from openai import APIConnectionError, APIStatusError, AsyncOpenAI, omit
from openai.types.responses import ResponseInputParam, ResponseTextConfigParam, ToolParam
from pydantic import TypeAdapter

from relay.llm.config import ModelConfig, Rates
from relay.llm.types import (
    JsonObject,
    ModelError,
    ModelReply,
    ModelRequest,
    RetryableModelError,
    ToolCall,
    Usage,
)
from relay.observability.tracing import Tracer

_OBJECT = TypeAdapter(JsonObject)


class Backend(Protocol):
    """Implement one attempt; the managed boundary owns all retries and deadlines."""

    async def generate(self, request: ModelRequest) -> ModelReply:
        """Return public output items, proposals and actual usage for this attempt."""
        ...


def retry_delay(value: str | None) -> float | None:
    """Honor numeric or HTTP-date Retry-After, bounded by the enclosing run deadline."""
    if value is None:
        return None
    try:
        seconds = float(value)
        return max(0.0, min(seconds, 120.0)) if math.isfinite(seconds) else None
    except ValueError:
        try:
            return max(
                0.0, min((parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds(), 120.0)
            )
        except (ValueError, TypeError, OverflowError):
            return None


class OpenAIBackend:
    """Use Responses API function calls without automatic SDK retries or temperature."""

    def __init__(self, client: AsyncOpenAI, config: ModelConfig) -> None:
        """Accept an owned SDK client so HTTP behavior can be tested without a paid API."""
        self.client, self.config = client, config

    async def generate(self, request: ModelRequest) -> ModelReply:
        """Keep opaque reasoning-continuation items in history, never logs or trace payloads."""
        definitions = [
            {
                "type": "function",
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
                "strict": False,
            }
            for tool in request.tools
        ]
        try:
            response = await self.client.responses.create(
                model=self.config.model,
                input=cast(ResponseInputParam, request.items),
                instructions=request.instructions,
                tools=cast(list[ToolParam], definitions),
                reasoning={"effort": self.config.reasoning_effort},
                max_output_tokens=self.config.max_output_tokens,
                parallel_tool_calls=False,
                text=cast(
                    ResponseTextConfigParam,
                    {
                        "format": {
                            "type": "json_schema",
                            "name": "reader_facts",
                            "strict": True,
                            "schema": request.response_schema,
                        }
                    },
                )
                if request.response_schema is not None
                else omit,
                tool_choice="none" if request.response_schema is not None else omit,
                store=False,
                include=["reasoning.encrypted_content"],
                service_tier="default",
                timeout=self.config.timeout_seconds,
            )
        except APIConnectionError:
            raise RetryableModelError() from None
        except APIStatusError as exc:
            if exc.status_code in (408, 409, 429) or exc.status_code >= 500:
                raise RetryableModelError(
                    retry_delay(exc.response.headers.get("retry-after"))
                ) from None
            raise ModelError(
                f"Model provider rejected the request (HTTP {exc.status_code})"
            ) from None
        if response.status != "completed" or response.usage is None:
            raise ModelError("Model response was incomplete or omitted usage; no tools executed")
        calls: list[ToolCall] = []
        items: list[JsonObject] = []
        for item in response.output:
            items.append(_OBJECT.validate_python(item.model_dump(mode="json", exclude_none=True)))
            if item.type == "function_call":
                try:
                    arguments = _OBJECT.validate_json(item.arguments, strict=True)
                    calls.append(
                        ToolCall(call_id=item.call_id, name=item.name, arguments=arguments)
                    )
                except ValueError:
                    raise ModelError(
                        "Model returned malformed tool arguments; no tools executed"
                    ) from None
            elif item.type == "message" and any(part.type == "refusal" for part in item.content):
                raise ModelError("Model refused this request; no tools executed")
        if len({call.call_id for call in calls}) != len(calls):
            raise ModelError("Model returned duplicate call identifiers")
        if not calls and not response.output_text.strip():
            raise ModelError("Model returned no usable text or tool calls")
        details = response.usage.input_tokens_details
        writes = details.cache_write_tokens_details
        if details.cache_write_tokens and (
            writes is None
            or writes.ttl_30m_tokens + writes.ttl_12h_tokens != details.cache_write_tokens
        ):
            raise ModelError("Provider cache-write usage is missing its pricing breakdown")
        return ModelReply(
            items=items,
            calls=calls,
            text=response.output_text,
            usage=Usage(
                input_tokens=response.usage.input_tokens,
                cached_input_tokens=details.cached_tokens,
                cache_write_30m_tokens=writes.ttl_30m_tokens if writes else 0,
                cache_write_12h_tokens=writes.ttl_12h_tokens if writes else 0,
                output_tokens=response.usage.output_tokens,
            ),
        )


class FakeLLM:
    """Replay a script using the persisted sequence, so process restarts do not reset it."""

    def __init__(
        self,
        script: Sequence[ModelReply],
        *,
        latency_seconds: float = 0,
        script_id: str = "fake-alice-v1",
    ) -> None:
        """Allow tests and demos to choose exact outputs and realistic latency without spending."""
        self.script = tuple(script)
        self.latency_seconds = latency_seconds
        if not script_id or len(script_id) > 100 or latency_seconds < 0:
            raise ValueError("Fake script identifier and latency are invalid")
        self.script_id = script_id
        self.requests: list[ModelRequest] = []

    async def generate(self, request: ModelRequest) -> ModelReply:
        """Use the same async request contract as the real provider."""
        self.requests.append(request.model_copy(deep=True))
        await asyncio.sleep(self.latency_seconds)
        if request.sequence >= len(self.script):
            return text_reply("The scripted conversation is complete.")
        result = self.script[request.sequence].model_copy(deep=True)
        result.usage.source = "fake"
        return result


def text_reply(text: str) -> ModelReply:
    """Build a portable fake assistant response for scripts and tests."""
    return ModelReply(
        items=[{"role": "assistant", "content": text}], text=text, usage=Usage(source="fake")
    )


def tool_reply(name: str, arguments: JsonObject, call_id: str) -> ModelReply:
    """Build a fake tool proposal with the same continuation item as the Responses API."""
    call = ToolCall(call_id=call_id, name=name, arguments=arguments)
    return ModelReply(
        items=[
            {
                "type": "function_call",
                "call_id": call_id,
                "name": name,
                "arguments": json.dumps(arguments),
            }
        ],
        calls=[call],
        usage=Usage(source="fake"),
    )


def alice_script() -> list[ModelReply]:
    """Demonstrate a duplicate lookup, conversational confirmation, refund and verification."""
    return [
        tool_reply("list_charges", {}, "call_alice_charges"),
        tool_reply("search_policies", {"query": "duplicate charge refund"}, "call_alice_policy"),
        text_reply(
            "I found two $240 Corner Cafe charges. Would you like me to refund the duplicate?"
        ),
        tool_reply("get_charge", {"charge_id": "ch_alice_2"}, "call_alice_charge"),
        tool_reply(
            "issue_refund",
            {"charge_id": "ch_alice_2", "amount_cents": 24000, "reason": "duplicate_charge"},
            "call_alice_refund",
        ),
        tool_reply("list_refunds", {"charge_id": "ch_alice_2"}, "call_alice_verify"),
        text_reply(
            "Your $240 duplicate-charge refund was recorded. Refunds usually arrive in 3–5 business days."
        ),
    ]


class RequestLimiter:
    """Share provider pacing and concurrency across roles and trials in one process."""

    def __init__(self, config: ModelConfig) -> None:
        """Use the strictest settings of roles sharing the same provider model."""
        self.slots = asyncio.Semaphore(config.max_concurrent)
        self.pace = asyncio.Lock()
        self.next_request = 0.0
        self.interval = 60 / config.requests_per_minute

    async def wait(self, sleep: Callable[[float], Awaitable[None]]) -> None:
        """Reserve an arrival slot without letting concurrent callers overtake its delay."""
        async with self.pace:
            await sleep(max(0.0, self.next_request - time.monotonic()))
            self.next_request = time.monotonic() + self.interval


class ManagedLLM:
    """Apply process-local pacing, concurrency, timeout, retries and exact usage accounting."""

    def __init__(
        self,
        backend: Backend,
        config: ModelConfig,
        rates: Rates,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        limiter: RequestLimiter | None = None,
    ) -> None:
        """Share this instance across local runs; a distributed limiter arrives with workers."""
        self.backend, self.config, self.rates, self.sleep = backend, config, rates, sleep
        self.limiter = limiter or RequestLimiter(config)

    async def generate(self, request: ModelRequest, *, tracer: Tracer | None = None) -> ModelReply:
        """Bound input size and retry only explicitly transient errors, never cancellations."""
        if len(request.model_dump_json().encode()) > self.config.max_input_bytes:
            raise ModelError("Conversation exceeds configured input size; start a new thread")
        async with self.limiter.slots:
            for attempt in range(self.config.max_attempts):
                # Fake latency is explicit; provider arrival pacing spends time but tests spend no tokens.
                if not isinstance(self.backend, FakeLLM):
                    await self.limiter.wait(self.sleep)
                try:
                    context = (
                        tracer.span(
                            "llm.attempt",
                            kind="generation",
                            model="FakeLLM"
                            if isinstance(self.backend, FakeLLM)
                            else self.config.model,
                        )
                        if tracer
                        else nullcontext()
                    )
                    with context as span:
                        async with asyncio.timeout(self.config.timeout_seconds):
                            result = await self.backend.generate(request)
                        result.cost_nano_usd = self.rates.cost(result.usage)
                        if span is not None:
                            span.usage, span.cost_nano_usd = result.usage, result.cost_nano_usd
                        return result
                except (RetryableModelError, TimeoutError) as exc:
                    if attempt + 1 == self.config.max_attempts:
                        raise ModelError(
                            "Model attempts exhausted; reopen this thread to retry"
                        ) from None
                    delay = exc.retry_after if isinstance(exc, RetryableModelError) else None
                    await self.sleep(
                        delay if delay is not None else 0.5 * 2**attempt + random.uniform(0, 0.25)
                    )
        raise AssertionError("Validated attempt count must be positive")
