"""Audited handoffs that remain available when other business actions are refused."""

from datetime import datetime
from uuid import uuid4

from relay.db.domain_repository import DomainRepository
from relay.db.models import Ticket
from relay.domain.rules import text_value
from relay.domain.runtime import DomainRuntime
from relay.domain.types import ActionResult, CustomerScope, TicketView


async def create_handoff_ticket(
    runtime: DomainRuntime,
    scope: CustomerScope,
    *,
    summary: str,
    category: str,
    idempotency_key: str,
) -> ActionResult:
    """Create a customer-scoped ticket exactly once without inventing an escalation."""
    text_value(summary, "summary", 2000)
    text_value(category, "category", 40)

    async def mutate(repo: DomainRepository, now: datetime) -> ActionResult:
        row = Ticket(
            sandbox_id=scope.sandbox_id,
            id=f"tkt_{uuid4().hex}",
            customer_id=scope.customer_id,
            summary=summary,
            category=category,
            notes="",
            status="open",
            idempotency_key=idempotency_key,
            created_at=now,
        )
        repo.session.add(row)
        return ActionResult(
            operation="create_handoff_ticket",
            sandbox_id=scope.sandbox_id,
            customer_id=scope.customer_id,
            record_id=row.id,
            status="open",
            created_at=now,
        )

    return await runtime.write(
        scope,
        "create_handoff_ticket",
        idempotency_key,
        {"summary": summary, "category": category},
        mutate,
    )


async def list_tickets(runtime: DomainRuntime, scope: CustomerScope) -> list[TicketView]:
    """List customer-visible ticket facts, excluding internal historical notes."""
    async with runtime.factory.begin() as session:
        repo = DomainRepository(session, scope)
        await repo.identity()
        rows = await session.scalars(repo.owned(Ticket).order_by(Ticket.created_at, Ticket.id))
        return [TicketView.model_validate(row) for row in rows]
