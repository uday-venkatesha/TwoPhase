"""Flat, strict tool contracts; identity fields belong to the trusted caller."""

from typing import Annotated, Literal

from mcp.server.mcpserver.utilities.func_metadata import ArgModelBase
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from relay.domain.types import CardView, ChargeView, CustomerScope, FeeView, RefundView, TicketView
from relay.policy.schema import RuleId

type Identifier = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=100)]
type Key = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=200)]
type Message = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=2000)]
type Days = Annotated[int, Field(strict=True, ge=1, le=36500)]


class Input(ArgModelBase):
    """Reject extra fields and coercion, including SDK JSON-string convenience conversion."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class IdentityInput(Input):
    """Accept context injected by our caller; Phase 4 removes it from model-visible schemas."""

    sandbox_id: Annotated[
        Identifier, Field(pattern=r"^sbx_[a-z0-9_]+$", description="Trusted caller's sandbox")
    ]
    customer_id: Annotated[
        Identifier,
        Field(pattern=r"^cus_[a-z0-9_]+$", description="Customer from verified application state"),
    ]
    actor_id: Annotated[
        Identifier,
        Field(
            pattern=r"^usr_[a-z0-9_]+$",
            description="Customer persona from trusted application state",
        ),
    ]

    def scope(self) -> CustomerScope:
        """Keep identity separate from tool-specific business arguments."""
        return CustomerScope(
            sandbox_id=self.sandbox_id, customer_id=self.customer_id, actor_id=self.actor_id
        )


class CardInput(IdentityInput):
    """Target one customer-owned card."""

    card_id: Identifier
    idempotency_key: Key


class LockInput(CardInput):
    """Distinguish ordinary customer locks from suspected-fraud locks."""

    reason: Literal["customer_request", "suspected_fraud"]


class TicketInput(IdentityInput):
    """Create an audited handoff instead of merely claiming escalation."""

    summary: Message
    category: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=40)]
    idempotency_key: Key


class ChargesInput(IdentityInput):
    """Bound optional customer charge filters."""

    merchant: (
        Annotated[str, StringConstraints(strict=True, min_length=1, max_length=120)] | None
    ) = None
    days: Days | None = None
    status: Literal["pending", "settled"] | None = None


class ChargeInput(IdentityInput):
    """Read an exact owned charge ID."""

    charge_id: Identifier


class RefundInput(ChargeInput):
    """Allow positive whole cents only, never numeric strings, floats or booleans."""

    amount_cents: Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
    reason: Literal["duplicate_charge"]
    idempotency_key: Key


class RefundsInput(IdentityInput):
    """Optionally restrict refund history to one owned charge."""

    charge_id: Identifier | None = None


class FeesInput(IdentityInput):
    """Bound a fee-history lookback using the scenario clock."""

    days: Days | None = None


class ReversalInput(IdentityInput):
    """Reverse one eligible fee exactly once."""

    fee_id: Identifier
    idempotency_key: Key


class DisputeInput(ChargeInput):
    """Open a dispute without providing any resolution operation."""

    reason: Message
    idempotency_key: Key


class SearchInput(Input):
    """Search only our reviewed handbook, never visitor text."""

    query: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=500)]


class PolicyInput(Input):
    """Look up an exact numbered internal policy."""

    policy_id: RuleId


class CardsOutput(BaseModel):
    """Return card status snapshots with last-four digits only."""

    cards: list[CardView]


class ChargesOutput(BaseModel):
    """Return owned charge facts; descriptions remain untrusted for the future reader."""

    charges: list[ChargeView]


class RefundsOutput(BaseModel):
    """Return refund history without internal retry keys."""

    refunds: list[RefundView]


class FeesOutput(BaseModel):
    """Return assessed fees belonging to the customer."""

    fees: list[FeeView]


class TicketsOutput(BaseModel):
    """Return ticket facts while excluding internal notes."""

    tickets: list[TicketView]


class PolicyOutput(BaseModel):
    """Return a numbered internal rule; callers must not reveal internal thresholds to customers."""

    policy_id: RuleId
    title: str
    check: Literal["code", "judge", "code_and_judge"]
    description: str
