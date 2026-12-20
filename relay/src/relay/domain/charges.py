"""Customer-scoped charge lookups with deterministic scenario-time filtering."""

from datetime import timedelta

from relay.db.domain_repository import DomainRepository
from relay.db.models import Charge
from relay.domain.rules import require, text_value, validate_days
from relay.domain.runtime import DomainRuntime
from relay.domain.types import ChargeView, CustomerScope


async def get_charge(runtime: DomainRuntime, scope: CustomerScope, charge_id: str) -> ChargeView:
    """Return an owned charge or the same not-found error for absent and foreign IDs."""
    async with runtime.factory.begin() as session:
        repo = DomainRepository(session, scope)
        await repo.identity()
        return ChargeView.model_validate(await repo.get(Charge, charge_id))


async def list_charges(
    runtime: DomainRuntime,
    scope: CustomerScope,
    *,
    merchant: str | None = None,
    days: int | None = None,
    status: str | None = None,
) -> list[ChargeView]:
    """Filter owned charges by exact merchant, age and settlement state."""
    validate_days(days)
    if merchant is not None:
        text_value(merchant, "merchant", 120)
    require(status in (None, "pending", "settled"), "invalid_input", "Unknown charge status")
    async with runtime.factory.begin() as session:
        repo = DomainRepository(session, scope)
        _, sandbox = await repo.identity()
        query = repo.owned(Charge).where(Charge.charged_at <= sandbox.as_of)
        if merchant is not None:
            query = query.where(Charge.merchant == merchant)
        if days is not None:
            query = query.where(Charge.charged_at >= sandbox.as_of - timedelta(days=days))
        if status is not None:
            query = query.where(Charge.status == status)
        rows = await session.scalars(query.order_by(Charge.charged_at, Charge.id))
        return [ChargeView.model_validate(row) for row in rows]
