"""Customer-scoped queries and retry receipts used by the internal domain services."""

from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import Select, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from relay.db.models import (
    Card,
    Charge,
    Customer,
    Dispute,
    Fee,
    FeeReversal,
    OperationReceipt,
    Refund,
    Sandbox,
    Ticket,
    User,
)
from relay.domain.errors import DomainError
from relay.domain.types import CustomerScope


class DomainRepository:
    """Apply sandbox and customer ownership to every business query."""

    def __init__(self, session: AsyncSession, scope: CustomerScope) -> None:
        """Bind a single transaction to one trusted identity."""
        self.session = session
        self.scope = scope
        self.approval_role: Literal["approver", "supervisor"] | None = None

    def owned[T: Card | Charge | Refund | Fee | FeeReversal | Dispute | Ticket](
        self, model: type[T]
    ) -> Select[T]:
        """Start a query that cannot omit either ownership column."""
        return select(model).where(
            model.sandbox_id == self.scope.sandbox_id,
            model.customer_id == self.scope.customer_id,
        )

    async def get[T: Card | Charge | Refund | Fee | FeeReversal | Dispute | Ticket](
        self, model: type[T], record_id: str
    ) -> T:
        """Return an owned row or the same failure for absent and foreign IDs."""
        row = await self.session.scalar(self.owned(model).where(model.id == record_id))
        if row is None:
            raise DomainError("not_found", "Record not found")
        return row

    async def identity(self, *, write: bool = False) -> tuple[Customer, Sandbox]:
        """Validate the persona and lock the customer before any write or receipt insert."""
        # Bound database waits for every service transaction, including reads.
        await self.session.execute(text("SET LOCAL statement_timeout = '10s'"))
        await self.session.execute(text("SET LOCAL lock_timeout = '5s'"))
        statement = select(Customer).where(
            Customer.sandbox_id == self.scope.sandbox_id, Customer.id == self.scope.customer_id
        )
        # All writers take this lock first, before foreign-key inserts take key-share locks.
        if write:
            statement = statement.with_for_update()
        customer = await self.session.scalar(statement)
        actor = await self.session.scalar(
            select(User).where(
                User.sandbox_id == self.scope.sandbox_id,
                User.id == self.scope.actor_id,
                User.customer_id == self.scope.customer_id,
                User.role == "customer",
            )
        )
        sandbox = await self.session.get(Sandbox, self.scope.sandbox_id)
        if customer is None or actor is None or sandbox is None:
            raise DomainError("not_found", "Customer context not found")
        if write and sandbox.is_template:
            raise DomainError("template_read_only", "Create a sandbox copy before changing records")
        return customer, sandbox

    async def reserve(self, receipt: OperationReceipt) -> tuple[OperationReceipt, bool]:
        """Use a database uniqueness constraint to reserve or retrieve a retry key."""
        inserted = await self.session.scalar(
            insert(OperationReceipt)
            .values(
                sandbox_id=receipt.sandbox_id,
                id=receipt.id,
                customer_id=receipt.customer_id,
                idempotency_key=receipt.idempotency_key,
                request=receipt.request,
                response=receipt.response,
                created_at=receipt.created_at,
            )
            .on_conflict_do_nothing(
                index_elements=[OperationReceipt.sandbox_id, OperationReceipt.idempotency_key]
            )
            .returning(OperationReceipt.id)
        )
        stored = await self.session.scalar(
            select(OperationReceipt).where(
                OperationReceipt.sandbox_id == self.scope.sandbox_id,
                OperationReceipt.idempotency_key == receipt.idempotency_key,
            )
        )
        if stored is None:
            raise RuntimeError("Reserved operation receipt is missing")
        return stored, inserted is not None

    async def refunded(self, charge_id: str) -> int:
        """Sum all existing refunds, including imported fixture history."""
        query = self.owned(Refund).where(Refund.charge_id == charge_id).subquery()
        return int(
            await self.session.scalar(select(func.coalesce(func.sum(query.c.amount_cents), 0))) or 0
        )

    async def duplicate_exists(self, charge: Charge, window_hours: int) -> bool:
        """Find an earlier settled same-merchant, same-amount charge in the configured window."""
        return (
            await self.session.scalar(
                self.owned(Charge)
                .where(
                    Charge.status == "settled",
                    Charge.merchant == charge.merchant,
                    Charge.amount_cents == charge.amount_cents,
                    Charge.charged_at < charge.charged_at,
                    Charge.charged_at >= charge.charged_at - timedelta(hours=window_hours),
                )
                .limit(1)
            )
            is not None
        )

    async def dispute_exists(self, charge_id: str) -> bool:
        """Find a dispute belonging to the target charge in the current scope."""
        return (
            await self.session.scalar(
                self.owned(Dispute).where(Dispute.charge_id == charge_id).limit(1)
            )
            is not None
        )

    async def reversal_exists(self, fee_id: str) -> bool:
        """Check whether this fee has already been reversed, regardless of age."""
        return (
            await self.session.scalar(
                self.owned(FeeReversal).where(FeeReversal.fee_id == fee_id).limit(1)
            )
            is not None
        )

    async def reversal_count(self, cutoff: datetime, now: datetime) -> int:
        """Count reversals within the inclusive rolling calendar window."""
        query = (
            self.owned(FeeReversal)
            .where(FeeReversal.created_at >= cutoff, FeeReversal.created_at <= now)
            .subquery()
        )
        return int(await self.session.scalar(select(func.count()).select_from(query)) or 0)
