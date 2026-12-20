"""Verify persisted scenario data, database constraints and independent sandbox copies."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.db.fixtures import SCENARIO_TIME
from relay.db.models import (
    BUSINESS_MODELS,
    AuditLog,
    Base,
    Card,
    Charge,
    Customer,
    Fee,
    FeeReversal,
    Refund,
    Sandbox,
)
from relay.db.repositories import Repository
from relay.db.sandboxes import clone_sandbox, seed_template

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def sandbox_id() -> str:
    """Give each test its own identifier even if a local demo is already seeded."""
    return f"sbx_test_{uuid4().hex}"


async def test_seed_is_repeatable_and_every_record_is_scoped(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A second committed bootstrap preserves row identities, values and one audit event."""
    scope = sandbox_id()
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=scope)
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=scope)
        assert len(await Repository(session, Customer, sandbox_id=scope).list()) == 50
        assert len(await Repository(session, Charge, sandbox_id=scope).list()) == 100
        for model in (*BUSINESS_MODELS, AuditLog):
            rows = await Repository(session, model, sandbox_id=scope).list()
            assert rows
            assert all(row.sandbox_id == scope for row in rows)
            assert all(row.created_at.utcoffset().total_seconds() == 0 for row in rows)
        assert len(await Repository(session, AuditLog, sandbox_id=scope).list()) == 1
        result = await session.execute(
            text(
                "SELECT table_name FROM information_schema.columns "
                "WHERE table_schema='public' AND column_name='sandbox_id'"
            )
        )
        assert set(result.scalars()) == set(Base.metadata.tables)
        for model in (Charge, Refund, Fee, FeeReversal):
            for row in await Repository(session, model, sandbox_id=scope).list():
                assert type(row.amount_cents) is int


async def test_clone_copies_rows_without_sharing_state(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Copies preserve local IDs and references, but changes cannot affect the source or sibling."""
    source, first, second = sandbox_id(), sandbox_id(), sandbox_id()
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=source)
        await clone_sandbox(session, source_id=source, sandbox_id=first, now=SCENARIO_TIME)
        await clone_sandbox(session, source_id=source, sandbox_id=second, now=SCENARIO_TIME)
    async with db_factory.begin() as session:
        for model in BUSINESS_MODELS:
            originals = await Repository(session, model, sandbox_id=source).list()
            copies = await Repository(session, model, sandbox_id=first).list()
            assert len(copies) == len(originals)
            for original, copy in zip(originals, copies, strict=True):
                assert original is not copy
                for column in model.__table__.columns:
                    if column.key != "sandbox_id":
                        assert getattr(original, column.key) == getattr(copy, column.key)
        alice = await Repository(session, Customer, sandbox_id=first).get("cus_alice")
        assert alice is not None
        alice.name = "Changed in first copy"
        charge = await Repository(session, Charge, sandbox_id=first).get("ch_alice_1")
        assert charge is not None
        charge.description = "Changed independently"
    async with db_factory.begin() as session:
        for scope in (source, second):
            alice = await Repository(session, Customer, sandbox_id=scope).get("cus_alice")
            charge = await Repository(session, Charge, sandbox_id=scope).get("ch_alice_1")
            assert alice is not None and alice.name == "Alice"
            assert charge is not None and charge.description != "Changed independently"
        target = await session.get(Sandbox, first)
        assert target is not None and target.as_of == SCENARIO_TIME and not target.is_template
        assert target.expires_at - target.created_at == timedelta(hours=24)
        audit = await Repository(session, AuditLog, sandbox_id=first).list()
        assert [event.operation for event in audit] == ["sandbox.clone"]


async def test_repository_requires_scope_and_filters_unknown_ids(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Missing scope fails before querying, and a different sandbox cannot read a known ID."""
    scope = sandbox_id()
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=scope)
        with pytest.raises(TypeError, match="sandbox_id"):
            Repository(session, Customer)
        with pytest.raises(ValueError, match="sandbox_id"):
            Repository(session, Customer, sandbox_id="")
        foreign = Repository(session, Customer, sandbox_id=sandbox_id())
        assert await foreign.get("cus_alice") is None
        assert await foreign.list() == []
        with pytest.raises(ValueError, match="different sandbox"):
            await foreign.add(
                Customer(sandbox_id=scope, id="cus_extra", name="Extra", email="extra@example.test")
            )


async def test_database_rejects_cross_sandbox_parent_reference(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Even a direct insert cannot attach another sandbox's customer to a card."""
    first, second = sandbox_id(), sandbox_id()
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=first)
        await seed_template(session, sandbox_id=second)
        session.add(
            Customer(
                sandbox_id=first, id="cus_only_first", name="Only first", email="only@example.test"
            )
        )
    with pytest.raises(IntegrityError):
        async with db_factory.begin() as session:
            session.add(
                Card(
                    sandbox_id=second,
                    id="card_cross",
                    customer_id="cus_only_first",
                    last4="0000",
                    status="active",
                )
            )
            await session.flush()


async def test_database_rejects_wrong_customer_on_charge(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A card and its charge must identify the same customer, as well as the same sandbox."""
    scope = sandbox_id()
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=scope)
    with pytest.raises(IntegrityError):
        async with db_factory.begin() as session:
            session.add(
                Charge(
                    sandbox_id=scope,
                    id="ch_wrong_owner",
                    customer_id="cus_bob",
                    card_id="card_alice",
                    amount_cents=1000,
                    currency="USD",
                    merchant="Demo",
                    description="test",
                    status="settled",
                    charged_at=SCENARIO_TIME,
                )
            )
            await session.flush()


@pytest.mark.parametrize("amount", [1.5, True, -100, 0])
async def test_invalid_money_cannot_be_persisted(
    db_factory: async_sessionmaker[AsyncSession],
    amount: object,
) -> None:
    """Reject fractional, boolean, negative and zero charges through actual Postgres writes."""
    scope = sandbox_id()
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=scope)
    with pytest.raises((StatementError, IntegrityError)):
        async with db_factory.begin() as session:
            charge = await Repository(session, Charge, sandbox_id=scope).get("ch_alice_1")
            assert charge is not None
            charge.amount_cents = amount
            await session.flush()


async def test_provisioning_failure_rolls_back_all_rows(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A failure after copying leaves neither a sandbox nor any business or audit rows."""
    source, target = sandbox_id(), sandbox_id()
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=source)
    with pytest.raises(RuntimeError, match="simulated failure"):
        async with db_factory.begin() as session:
            await clone_sandbox(session, source_id=source, sandbox_id=target)
            raise RuntimeError("simulated failure")
    async with db_factory.begin() as session:
        assert await session.get(Sandbox, target) is None
        for model in (*BUSINESS_MODELS, AuditLog):
            assert await Repository(session, model, sandbox_id=target).list() == []


async def test_clone_rejects_existing_target_and_non_template_source(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Never silently reuse an existing visitor's sandbox or clone mutable visitor data."""
    source, target = sandbox_id(), sandbox_id()
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=source)
        await clone_sandbox(session, source_id=source, sandbox_id=target)
    async with db_factory.begin() as session:
        with pytest.raises(ValueError, match="already exists"):
            await clone_sandbox(session, source_id=source, sandbox_id=target)
        with pytest.raises(ValueError, match="existing template"):
            await clone_sandbox(session, source_id=target, sandbox_id=sandbox_id())
        with pytest.raises(ValueError, match="existing template"):
            await clone_sandbox(session, source_id=sandbox_id(), sandbox_id=sandbox_id())


async def test_provisioning_requires_explicit_transaction(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Make the caller acknowledge the atomic boundary instead of leaving partial work."""
    async with db_factory() as session:
        with pytest.raises(ValueError, match="explicit transaction"):
            await seed_template(session)
        with pytest.raises(ValueError, match="explicit transaction"):
            await clone_sandbox(session, sandbox_id=sandbox_id())


async def test_vector_extension_is_enabled(db_factory: async_sessionmaker[AsyncSession]) -> None:
    """Verify the Alembic migration enabled the real extension for later search."""
    async with db_factory.begin() as session:
        assert (
            await session.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
            == "1.0.0"
        )
