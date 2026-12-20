"""Refund services that recheck financial facts while holding the customer's lock."""

from datetime import datetime
from uuid import uuid4

from relay.db.domain_repository import DomainRepository
from relay.db.models import Charge, Refund
from relay.domain.rules import positive_cents, refund_ceiling, require, text_value
from relay.domain.runtime import DomainRuntime
from relay.domain.types import ActionResult, CustomerScope, RefundView


async def issue_refund(
    runtime: DomainRuntime,
    scope: CustomerScope,
    *,
    charge_id: str,
    amount_cents: int,
    reason: str,
    idempotency_key: str,
) -> ActionResult:
    """Refund an eligible duplicate without exceeding its remaining settled amount."""
    text_value(charge_id, "charge_id", 100)
    require(reason == "duplicate_charge", "invalid_input", "Unsupported refund reason")
    # Validate before replay as Python considers True == 1 in dictionary comparisons.
    positive_cents(amount_cents)

    async def mutate(repo: DomainRepository, now: datetime) -> ActionResult:
        charge = await repo.get(Charge, charge_id)
        refunded = await repo.refunded(charge_id)
        refund_ceiling(charge.status, amount_cents, charge.amount_cents, refunded)
        require(
            charge.charged_at <= now, "future_charge", "Charge is dated after the scenario clock"
        )
        require(
            await repo.duplicate_exists(charge, runtime.policies.duplicate.window_hours),
            "not_duplicate",
            "Charge is not the later settled duplicate",
        )
        require(
            not await repo.dispute_exists(charge_id),
            "already_disputed",
            "An open dispute prevents a refund",
        )
        row = Refund(
            sandbox_id=scope.sandbox_id,
            id=f"rf_{uuid4().hex}",
            customer_id=scope.customer_id,
            charge_id=charge_id,
            amount_cents=amount_cents,
            reason=reason,
            idempotency_key=idempotency_key,
            created_at=now,
        )
        repo.session.add(row)
        return ActionResult(
            operation="issue_refund",
            sandbox_id=scope.sandbox_id,
            customer_id=scope.customer_id,
            record_id=row.id,
            amount_cents=amount_cents,
            created_at=now,
        )

    return await runtime.write(
        scope,
        "issue_refund",
        idempotency_key,
        {"charge_id": charge_id, "amount_cents": amount_cents, "reason": reason},
        mutate,
    )


async def list_refunds(
    runtime: DomainRuntime, scope: CustomerScope, *, charge_id: str | None = None
) -> list[RefundView]:
    """List only the authenticated customer's refunds, optionally for an owned charge."""
    async with runtime.factory.begin() as session:
        repo = DomainRepository(session, scope)
        await repo.identity()
        query = repo.owned(Refund)
        if charge_id is not None:
            await repo.get(Charge, charge_id)
            query = query.where(Refund.charge_id == charge_id)
        rows = await session.scalars(query.order_by(Refund.created_at, Refund.id))
        return [RefundView.model_validate(row) for row in rows]
