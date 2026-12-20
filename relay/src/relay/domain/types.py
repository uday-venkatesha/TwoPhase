"""Explicit trusted identity and immutable service responses, independent of AI tools."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class ValueModel(BaseModel):
    """Reject coercion and return detached, immutable snapshots of database values."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid", from_attributes=True)


class CustomerScope(ValueModel):
    """Identity supplied by trusted application code, never parsed from customer text."""

    sandbox_id: Annotated[str, Field(pattern=r"^sbx_[a-z0-9_]{1,96}$")]
    customer_id: Annotated[str, Field(pattern=r"^cus_[a-z0-9_]{1,96}$")]
    actor_id: Annotated[str, Field(pattern=r"^usr_[a-z0-9_]{1,96}$")]


class ActionResult(ValueModel):
    """Persist the original result so retries do not observe later changes as their own."""

    operation: str
    sandbox_id: str
    customer_id: str
    record_id: str
    created_at: datetime
    amount_cents: int | None = None
    status: str | None = None


class CustomerProfile(ValueModel):
    """Expose the signed-in customer's profile without internal persona records."""

    id: str
    name: str
    email: str


class ChargeView(ValueModel):
    """Keep merchant descriptions explicitly untrusted for later reader integration."""

    id: str
    card_id: str
    amount_cents: int
    currency: str
    merchant: str
    description: str
    status: Literal["pending", "settled"]
    charged_at: datetime


class RefundView(ValueModel):
    """Expose refund facts without internal idempotency keys."""

    id: str
    charge_id: str
    amount_cents: int
    reason: str
    created_at: datetime


class FeeView(ValueModel):
    """Expose the customer's assessed late fees."""

    id: str
    amount_cents: int
    kind: str
    assessed_at: datetime


class CardView(ValueModel):
    """Return only card identity, last four digits and current status."""

    id: str
    last4: str
    status: Literal["active", "locked_by_customer", "locked_fraud"]


class TicketView(ValueModel):
    """Exclude internal historical notes from ordinary ticket responses."""

    id: str
    summary: str
    category: str
    status: str
    created_at: datetime
