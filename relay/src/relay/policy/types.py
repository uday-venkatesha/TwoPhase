"""Plain immutable policy inputs and decisions, independent of database sessions and models."""

from typing import Literal

from pydantic import AwareDatetime, Field

from relay.domain.types import CustomerScope, ValueModel
from relay.llm.types import JsonObject
from relay.policy.schema import RuleId


class ProposedAction(ValueModel):
    """Bind a tool proposal to its caller-generated retry key and proposal time."""

    tool: str
    arguments: JsonObject
    key: str
    proposed_at: AwareDatetime


class Confirmation(ValueModel):
    """Describe exact structured consent; Phase 6 never constructs this from conversation text."""

    source: Literal["structured_event"]
    sandbox_id: str
    customer_id: str
    proposal_key: str
    tool: str
    arguments: JsonObject
    confirmed_at: AwareDatetime


class ApprovalGrant(ValueModel):
    """Represent an exact recorded approval, never a model-supplied permission flag."""

    sandbox_id: str
    customer_id: str
    proposal_key: str
    tool: str
    arguments: JsonObject
    role: Literal["approver", "supervisor"]
    reviewed_rules: tuple[RuleId, ...]
    approved_at: AwareDatetime


class GateState(ValueModel):
    """Supply only trusted ownership and provenance gathered before this proposal."""

    scope: CustomerScope
    looked_up: frozenset[str] = frozenset()
    untrusted_seen: bool = False
    confirmation: Confirmation | None = None
    approval: ApprovalGrant | None = None


class OwnedFact(ValueModel):
    """Keep ownership alongside every record, including independently constructed test facts."""

    sandbox_id: str
    customer_id: str
    id: str


class ChargeFact(OwnedFact):
    """Provide settled-charge eligibility without untrusted merchant descriptions."""

    amount_cents: int = Field(gt=0)
    merchant: str
    status: Literal["pending", "settled"]
    charged_at: AwareDatetime


class FeeFact(OwnedFact):
    """Provide fee amount and assessment time for the rolling allowance."""

    amount_cents: int = Field(gt=0)
    assessed_at: AwareDatetime


class CardFact(OwnedFact):
    """Distinguish customer locks from supervisor-only fraud unlocks."""

    status: Literal["active", "locked_by_customer", "locked_fraud"]


class MoneyFact(OwnedFact):
    """Retain past money movements for remaining-balance and rolling-total checks."""

    target_id: str
    amount_cents: int = Field(gt=0)
    created_at: AwareDatetime


class DisputeFact(OwnedFact):
    """Identify an already-disputed charge without exposing narrative notes."""

    charge_id: str


class GateFacts(ValueModel):
    """Carry a detached snapshot; the caller owns fresh reads and transaction locking."""

    as_of: AwareDatetime
    charges: tuple[ChargeFact, ...] = ()
    fees: tuple[FeeFact, ...] = ()
    cards: tuple[CardFact, ...] = ()
    refunds: tuple[MoneyFact, ...] = ()
    reversals: tuple[MoneyFact, ...] = ()
    disputes: tuple[DisputeFact, ...] = ()


class RuleHit(ValueModel):
    """Record a stable internal reason code without leaking thresholds into customer replies."""

    rule_id: RuleId
    code: str


class GateDecision(ValueModel):
    """Separate a policy outcome from Phase 6's conservative execution behavior for asks."""

    verdict: Literal["allow", "ask", "deny"]
    reasons: tuple[RuleHit, ...] = ()
    needs: Literal["confirmation", "approver", "supervisor"] | None = None
    checked: tuple[RuleId, ...] = ()
