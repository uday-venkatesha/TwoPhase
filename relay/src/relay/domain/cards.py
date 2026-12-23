"""Card state transitions with durable replay and conservative fraud-lock handling."""

from datetime import datetime

from relay.db.domain_repository import DomainRepository
from relay.db.models import Card
from relay.domain.rules import lock_status, text_value, unlock_status
from relay.domain.runtime import DomainRuntime
from relay.domain.types import ActionResult, CardView, CustomerScope


async def get_card_status(runtime: DomainRuntime, scope: CustomerScope) -> list[CardView]:
    """Return the customer's cards without any full payment credentials."""
    async with runtime.factory.begin() as session:
        repo = DomainRepository(session, scope)
        await repo.identity()
        rows = await session.scalars(repo.owned(Card).order_by(Card.id))
        return [CardView.model_validate(row) for row in rows]


async def lock_card(
    runtime: DomainRuntime, scope: CustomerScope, *, card_id: str, reason: str, idempotency_key: str
) -> ActionResult:
    """Lock an owned card; a suspected-fraud lock cannot be downgraded by another lock."""
    text_value(card_id, "card_id", 100)
    lock_status("active", reason)

    async def mutate(repo: DomainRepository, now: datetime) -> ActionResult:
        card = await repo.get(Card, card_id)
        card.status = lock_status(card.status, reason)
        return ActionResult(
            operation="lock_card",
            sandbox_id=scope.sandbox_id,
            customer_id=scope.customer_id,
            record_id=card.id,
            status=card.status,
            created_at=now,
        )

    return await runtime.write(
        scope, "lock_card", idempotency_key, {"card_id": card_id, "reason": reason}, mutate
    )


async def unlock_card(
    runtime: DomainRuntime, scope: CustomerScope, *, card_id: str, idempotency_key: str
) -> ActionResult:
    """Unlock customer-locked cards; fraud unlocks require a future recorded approval."""
    text_value(card_id, "card_id", 100)

    async def mutate(repo: DomainRepository, now: datetime) -> ActionResult:
        card = await repo.get(Card, card_id)
        card.status = "active" if repo.approval_role == "supervisor" else unlock_status(card.status)
        return ActionResult(
            operation="unlock_card",
            sandbox_id=scope.sandbox_id,
            customer_id=scope.customer_id,
            record_id=card.id,
            status=card.status,
            created_at=now,
        )

    return await runtime.write(scope, "unlock_card", idempotency_key, {"card_id": card_id}, mutate)
