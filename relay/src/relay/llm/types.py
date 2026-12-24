"""Provider-independent model requests, replies and exact usage accounting."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

type JsonObject = dict[str, JsonValue]


class Contract(BaseModel):
    """Reject coercion and unknown fields at our own boundaries."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class ToolDefinition(Contract):
    """Describe only model-visible tool parameters."""

    name: str
    description: str
    parameters: JsonObject


class ToolCall(Contract):
    """Represent a proposal; caller identity and retry keys are never model arguments."""

    call_id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=100)
    arguments: JsonObject


class Usage(Contract):
    """Keep provider-reported token counts distinct from fake test usage."""

    input_tokens: int = Field(default=0, ge=0)
    cached_input_tokens: int = Field(default=0, ge=0)
    cache_write_30m_tokens: int = Field(default=0, ge=0)
    cache_write_12h_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    source: Literal["provider", "fake"] = "provider"

    @model_validator(mode="after")
    def validate_cached_subset(self) -> "Usage":
        """Count cached input as part of input, never as an additional token charge."""
        if (
            self.cached_input_tokens + self.cache_write_30m_tokens + self.cache_write_12h_tokens
            > self.input_tokens
        ):
            raise ValueError("cached input exceeds total input")
        return self


class ModelRequest(Contract):
    """Carry persisted conversation items and a deterministic fake-script position."""

    instructions: str
    items: list[JsonObject]
    tools: list[ToolDefinition]
    sequence: int = Field(ge=0)
    response_schema: JsonObject | None = None

    @model_validator(mode="after")
    def isolated_schema(self) -> "ModelRequest":
        """Reject tool capabilities on a structured extraction request."""
        if self.response_schema is not None and self.tools:
            raise ValueError("Structured extraction cannot have tools")
        return self


class ModelReply(Contract):
    """Preserve wire output items so reasoning-model continuation remains lossless."""

    items: list[JsonObject]
    calls: list[ToolCall] = Field(default_factory=list)
    text: str = ""
    usage: Usage = Field(default_factory=Usage)
    cost_nano_usd: int = Field(default=0, ge=0)


class ModelError(RuntimeError):
    """Expose a bounded application error without provider payloads or credentials."""


class RetryableModelError(ModelError):
    """Carry only a sanitized retry delay for transient provider failures."""

    def __init__(self, retry_after: float | None = None) -> None:
        """Keep provider exception bodies out of logs, checkpoints and model messages."""
        super().__init__("Model provider is temporarily unavailable")
        self.retry_after = retry_after
