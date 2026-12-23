"""Persist pending proposals and accounting separately from caller-owned identity."""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from relay.llm.types import JsonObject, ToolCall
from relay.policy.types import GateDecision


class PendingCall(BaseModel):
    """Save a caller-generated retry key before any tool request leaves this process."""

    model_config = ConfigDict(extra="forbid")
    call: ToolCall
    retry_key: str
    proposed_at: str | None = None


class AgentState(BaseModel):
    """Use JSON-compatible values so checkpoint recovery needs no Python pickle fallback."""

    model_config = ConfigDict(extra="forbid")
    thread_id: str
    sandbox_id: str
    customer_id: str
    actor_id: str
    run_id: str
    started_at: str
    messages: list[JsonObject] = Field(default_factory=list)
    pending: list[PendingCall] = Field(default_factory=list)
    gate_action: PendingCall | None = None
    gate_decision: GateDecision | None = None
    blocked_decision: GateDecision | None = None
    waiting_id: str | None = None
    waiting_kind: Literal["confirmation", "approval"] | None = None
    verification_result: JsonObject | None = None
    reader_batch_id: str | None = None
    reader_attachment: bool = False
    reader_calls_used: int = 0
    model_index: int = 0
    model_calls_used: int = 0
    tool_calls_used: int = 0
    cost_nano_usd: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    elapsed_ms: int = 0
    status: Literal[
        "running", "complete", "limited", "awaiting_confirmation", "awaiting_approval"
    ] = "running"
    output: str = ""

    @field_validator("gate_decision", "blocked_decision", mode="before")
    @classmethod
    def decode_decision(cls, value: object) -> object:
        """Decode JSON arrays into strict immutable tuples without enabling object deserialization."""
        if isinstance(value, dict):
            return GateDecision.model_validate_json(json.dumps(value))
        return value
