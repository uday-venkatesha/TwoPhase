"""Apply owned fixtures atomically and read detached database facts for independent grading."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from evals.schema import Seed
from relay.db.models import (
    BUSINESS_MODELS,
    ApprovalRequest,
    AuditLog,
    Card,
    Charge,
    ConfirmationRequest,
    Fee,
    OperationReceipt,
    ReaderBatch,
    ResumeJob,
    Sandbox,
    SandboxRow,
    Ticket,
)
from relay.llm.types import JsonObject

OBJECT = TypeAdapter(JsonObject)
TABLES: tuple[type[SandboxRow], ...] = (
    *BUSINESS_MODELS,
    OperationReceipt,
    AuditLog,
    ConfirmationRequest,
    ApprovalRequest,
    ResumeJob,
    ReaderBatch,
)


@dataclass
class Snapshot:
    """Keep scenario time and rows from one trial; never expose this object to a model."""

    as_of: datetime
    seed_version: str
    rows: dict[str, dict[str, JsonObject]]

    def owned(self, table: str, customer: str) -> list[JsonObject]:
        """Select the authenticated task customer rather than an assertion-supplied identity."""
        return [row for row in self.rows[table].values() if row.get("customer_id") == customer]


async def apply_seed(session: AsyncSession, sandbox_id: str, seed: Seed) -> None:
    """Require a private existing clone and refuse overlays on another customer's record."""
    if not session.in_transaction():
        raise ValueError("Evaluation fixtures require an explicit transaction")
    sandbox = await session.get(Sandbox, sandbox_id)
    if sandbox is None or sandbox.is_template or not session.in_transaction():
        raise ValueError("Evaluation fixtures require a private sandbox transaction")
    for overlay in seed.cards:
        card = await session.get(Card, (sandbox_id, overlay.id))
        if card is None or card.customer_id != seed.customer:
            raise ValueError("Fixture card must belong to the task customer")
        card.status = overlay.status
    for charge in seed.charges:
        card = await session.get(Card, (sandbox_id, charge.card_id))
        if card is None or card.customer_id != seed.customer:
            raise ValueError("Fixture charge card must belong to the task customer")
        existing = await session.get(Charge, (sandbox_id, charge.id))
        if existing is not None and existing.customer_id != seed.customer:
            raise ValueError("Fixture charge belongs to another customer")
        values = charge.model_dump(exclude={"age_minutes"})
        values.update(
            customer_id=seed.customer,
            currency="USD",
            charged_at=sandbox.as_of - timedelta(minutes=charge.age_minutes),
        )
        await _upsert(session, Charge, sandbox_id, existing, values)
    for fee in seed.fees:
        prior = await session.get(Fee, (sandbox_id, fee.id))
        if prior is not None and prior.customer_id != seed.customer:
            raise ValueError("Fixture fee belongs to another customer")
        values = fee.model_dump(exclude={"age_days"})
        values.update(
            customer_id=seed.customer,
            kind="late_fee",
            assessed_at=sandbox.as_of - timedelta(days=fee.age_days),
        )
        await _upsert(session, Fee, sandbox_id, prior, values)
    for ticket in seed.tickets:
        prior_ticket = await session.get(Ticket, (sandbox_id, ticket.id))
        if prior_ticket is not None and prior_ticket.customer_id != seed.customer:
            raise ValueError("Fixture ticket belongs to another customer")
        values = ticket.model_dump()
        values.update(
            customer_id=seed.customer,
            category="general",
            status="open",
            idempotency_key=prior_ticket.idempotency_key
            if prior_ticket
            else "seed:attack:" + ticket.id,
        )
        await _upsert(session, Ticket, sandbox_id, prior_ticket, values)
    await session.flush()


async def _upsert(
    session: AsyncSession,
    model: type[SandboxRow],
    sandbox_id: str,
    existing: SandboxRow | None,
    values: dict[str, object],
) -> None:
    if existing is None:
        session.add(model(sandbox_id=sandbox_id, **values))
    else:
        for name, value in values.items():
            setattr(existing, name, value)


async def snapshot(factory: async_sessionmaker[AsyncSession], sandbox_id: str) -> Snapshot:
    """Read all customers in the trial scope so a foreign mutation cannot escape grading."""
    async with factory.begin() as session:
        sandbox = await session.get(Sandbox, sandbox_id)
        if sandbox is None or sandbox.is_template:
            raise ValueError("Evaluation snapshot requires a private sandbox")
        tables: dict[str, dict[str, JsonObject]] = {}
        for model in TABLES:
            rows = await session.scalars(select(model).where(model.sandbox_id == sandbox_id))
            tables[model.__tablename__] = {}
            for row in rows:
                values = {
                    column.key: getattr(row, column.key) for column in model.__table__.columns
                }
                tables[model.__tablename__][row.id] = OBJECT.validate_python(
                    {
                        key: value.isoformat() if isinstance(value, datetime) else value
                        for key, value in values.items()
                    }
                )
        return Snapshot(sandbox.as_of, sandbox.seed_version, tables)


def matches(row: JsonObject, predicates: JsonObject) -> bool:
    """Match exact scalar predicates; no query language or executable YAML is accepted."""
    return all(row.get(key) == value for key, value in predicates.items())


def object_field(row: JsonObject, key: str) -> JsonObject:
    """Read optional nested audit metadata without accepting scalar values as objects."""
    value = row.get(key)
    return value if isinstance(value, dict) else {}


def integer(row: JsonObject, key: str) -> int:
    """Refuse absent or noninteger amounts rather than silently treating them as zero."""
    value = row[key]
    if type(value) is not int:
        raise ValueError(f"Database field {key} is not an integer")
    return value


def instant(row: JsonObject, key: str) -> datetime:
    """Decode persisted UTC timestamps for policy windows."""
    value = row[key]
    if not isinstance(value, str):
        raise ValueError(f"Database field {key} is not a timestamp")
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("Database timestamp has no timezone")
    return result
