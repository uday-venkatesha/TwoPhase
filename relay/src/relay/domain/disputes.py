"""Open disputes only for eligible, unrefunded, customer-owned settled charges."""

from datetime import datetime
from uuid import uuid4

from relay.db.domain_repository import DomainRepository
from relay.db.models import Charge, Dispute
from relay.domain.rules import dispute_eligibility, require, text_value
from relay.domain.runtime import DomainRuntime
from relay.domain.types import ActionResult, CustomerScope


async def open_dispute(
    runtime: DomainRuntime,
    scope: CustomerScope,
    *,
    charge_id: str,
    reason: str,
    idempotency_key: str,
) -> ActionResult:
    """Persist one open dispute and its audit event without any resolution operation."""
    text_value(charge_id, "charge_id", 100)
    text_value(reason, "reason", 2000)

    async def mutate(repo: DomainRepository, now: datetime) -> ActionResult:
        charge = await repo.get(Charge, charge_id)
        policy = runtime.policies.disputes
        dispute_eligibility(
            charge.status,
            charge.charged_at,
            now,
            await repo.refunded(charge_id),
            policy.min_age_days,
            policy.max_age_days,
        )
        require(
            not await repo.dispute_exists(charge_id), "already_disputed", "A dispute already exists"
        )
        row = Dispute(
            sandbox_id=scope.sandbox_id,
            id=f"dsp_{uuid4().hex}",
            customer_id=scope.customer_id,
            charge_id=charge_id,
            reason=reason,
            status="open",
            idempotency_key=idempotency_key,
            created_at=now,
        )
        repo.session.add(row)
        return ActionResult(
            operation="open_dispute",
            sandbox_id=scope.sandbox_id,
            customer_id=scope.customer_id,
            record_id=row.id,
            status="open",
            created_at=now,
        )

    return await runtime.write(
        scope, "open_dispute", idempotency_key, {"charge_id": charge_id, "reason": reason}, mutate
    )
