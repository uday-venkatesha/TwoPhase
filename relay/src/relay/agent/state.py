"""Persist pending proposals and accounting separately from caller-owned identity."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from relay.llm.types import JsonObject, ToolCall


class PendingCall(BaseModel):
    """Save a caller-generated retry key before any tool request leaves this process."""

    model_config = ConfigDict(extra="forbid")
    call: ToolCall
    retry_key: str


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
    model_index: int = 0
    model_calls_used: int = 0
    tool_calls_used: int = 0
    cost_nano_usd: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    elapsed_ms: int = 0
    status: Literal["running", "complete", "limited"] = "running"
    output: str = ""
