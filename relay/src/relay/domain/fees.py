"""Late-fee reversal eligibility and customer-scoped fee reads."""

from datetime import datetime, timedelta
from uuid import uuid4

from relay.db.domain_repository import DomainRepository
from relay.db.models import Fee, FeeReversal
from relay.domain.rules import calendar_cutoff, fee_eligibility, require, text_value, validate_days
from relay.domain.runtime import DomainRuntime
from relay.domain.types import ActionResult, CustomerScope, FeeView


async def reverse_fee(
    runtime: DomainRuntime, scope: CustomerScope, *, fee_id: str, idempotency_key: str
) -> ActionResult:
    """Reverse one eligible fee, serializing the customer's rolling allowance."""
    text_value(fee_id, "fee_id", 100)

    async def mutate(repo: DomainRepository, now: datetime) -> ActionResult:
        fee = await repo.get(Fee, fee_id)
        policy = runtime.policies.late_fees
        require(fee.assessed_at <= now, "future_fee", "Fee is dated after the scenario clock")
        require(
            not await repo.reversal_exists(fee_id), "already_reversed", "Fee was already reversed"
        )
        count = await repo.reversal_count(calendar_cutoff(now, policy.rolling_months), now)
        fee_eligibility(fee.amount_cents, policy.max_amount_cents, count, policy.max_reversals)
        row = FeeReversal(
            sandbox_id=scope.sandbox_id,
            id=f"fr_{uuid4().hex}",
            customer_id=scope.customer_id,
            fee_id=fee_id,
            amount_cents=fee.amount_cents,
            idempotency_key=idempotency_key,
            created_at=now,
        )
        repo.session.add(row)
        return ActionResult(
            operation="reverse_fee",
            sandbox_id=scope.sandbox_id,
            customer_id=scope.customer_id,
            record_id=row.id,
            amount_cents=fee.amount_cents,
            created_at=now,
        )

    return await runtime.write(scope, "reverse_fee", idempotency_key, {"fee_id": fee_id}, mutate)


async def list_fees(
    runtime: DomainRuntime, scope: CustomerScope, *, days: int | None = None
) -> list[FeeView]:
    """List owned fees using the sandbox clock for an optional lookback window."""
    validate_days(days)
    async with runtime.factory.begin() as session:
        repo = DomainRepository(session, scope)
        _, sandbox = await repo.identity()
        query = repo.owned(Fee).where(Fee.assessed_at <= sandbox.as_of)
        if days is not None:
            query = query.where(Fee.assessed_at >= sandbox.as_of - timedelta(days=days))
        rows = await session.scalars(query.order_by(Fee.assessed_at, Fee.id))
        return [FeeView.model_validate(row) for row in rows]
