"""Validate model settings and calculate charges with integer nanodollars."""

from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field, field_validator

from relay.llm.types import Contract, Usage


class ModelConfig(Contract):
    """Bound every model call, concurrency slot and retry loop."""

    model: str = Field(min_length=1)
    reasoning_effort: Literal["none", "low", "medium", "high"]
    max_output_tokens: int = Field(ge=1, le=8192)
    max_input_bytes: int = Field(ge=1000, le=128000)
    timeout_seconds: int = Field(ge=1, le=60)
    max_attempts: int = Field(ge=1, le=3)
    requests_per_minute: int = Field(ge=1, le=600)
    max_concurrent: int = Field(ge=1, le=20)


class RunLimits(Contract):
    """Enforce finite model/tool loops and a per-run accounting budget."""

    max_tool_calls: int = Field(ge=1, le=8)
    max_model_calls: int = Field(ge=1, le=10)
    recursion_limit: int = Field(ge=3, le=25)
    timeout_seconds: int = Field(ge=1, le=120)
    tool_timeout_seconds: int = Field(ge=1, le=30)
    max_cost_nano_usd: int = Field(ge=1, le=10000000000)


class Models(Contract):
    """Validate independently configured agent, customer simulator and communication judge roles."""

    schema_version: Literal[1]
    agent: ModelConfig
    simulator: ModelConfig
    judge: ModelConfig
    reader: ModelConfig
    run: RunLimits


class Rates(Contract):
    """Represent published rates as decimal strings, never floating-point money."""

    input_usd_per_million: str
    cached_input_usd_per_million: str
    cache_write_30m_usd_per_million: str
    cache_write_12h_usd_per_million: str
    output_usd_per_million: str

    @field_validator(
        "input_usd_per_million",
        "cached_input_usd_per_million",
        "cache_write_30m_usd_per_million",
        "cache_write_12h_usd_per_million",
        "output_usd_per_million",
    )
    @classmethod
    def exact_rate(cls, value: str) -> str:
        """Reject rates that cannot be represented exactly at our nanodollar resolution."""
        try:
            rate = Decimal(value)
            scaled = rate * 1000
            if not rate.is_finite() or rate < 0 or scaled != scaled.to_integral_value():
                raise ValueError("rate must be nonnegative and exact in nanodollars per token")
        except InvalidOperation:
            raise ValueError("rate must be a decimal string") from None
        return value

    def cost(self, usage: Usage) -> int:
        """Charge cached tokens once at their lower rate; fake calls have zero provider cost."""
        if usage.source == "fake":
            return 0
        uncached = (
            usage.input_tokens
            - usage.cached_input_tokens
            - usage.cache_write_30m_tokens
            - usage.cache_write_12h_tokens
        )
        return (
            uncached * int(Decimal(self.input_usd_per_million) * 1000)
            + usage.cached_input_tokens * int(Decimal(self.cached_input_usd_per_million) * 1000)
            + usage.cache_write_30m_tokens
            * int(Decimal(self.cache_write_30m_usd_per_million) * 1000)
            + usage.cache_write_12h_tokens
            * int(Decimal(self.cache_write_12h_usd_per_million) * 1000)
            + usage.output_tokens * int(Decimal(self.output_usd_per_million) * 1000)
        )


class Pricing(Contract):
    """Record the rate source and verification date next to the model mapping."""

    schema_version: Literal[1]
    checked_on: str
    source: str
    models: dict[str, Rates]


def load_configuration(project: Path) -> tuple[Models, Rates]:
    """Fail before starting a run if its selected model has no reviewed price entry."""
    models = Models.model_validate(yaml.safe_load((project / "config/models.yaml").read_text()))
    pricing = Pricing.model_validate(yaml.safe_load((project / "config/pricing.yaml").read_text()))
    if any(
        role.model not in pricing.models
        for role in (models.agent, models.simulator, models.judge, models.reader)
    ):
        raise ValueError("Selected model is missing from config/pricing.yaml")
    return models, pricing.models[models.agent.model]


def role_rates(project: Path, model: ModelConfig) -> Rates:
    """Require an explicit reviewed price for each independently configured evaluation role."""
    pricing = Pricing.model_validate(yaml.safe_load((project / "config/pricing.yaml").read_text()))
    if model.model not in pricing.models:
        raise ValueError("Selected model is missing from config/pricing.yaml")
    return pricing.models[model.model]
