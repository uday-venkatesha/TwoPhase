"""Real Postgres tests isolated by an outer transaction, never by SQLite."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.config import Settings
from relay.db.sandboxes import clone_sandbox, seed_template
from relay.db.session import create_engine
from relay.domain.runtime import DomainRuntime
from relay.domain.types import CustomerScope
from relay.policy.loader import load_policies


@pytest_asyncio.fixture
async def db_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Give tests savepoint-backed sessions and roll back all their data afterward."""
    engine = create_engine(Settings())
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                yield async_sessionmaker(
                    connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
                )
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def domain(
    db_factory: async_sessionmaker[AsyncSession],
) -> tuple[DomainRuntime, CustomerScope]:
    """Create a private writable copy inside the test's rollback transaction."""
    source, target = f"sbx_source_{uuid4().hex}", f"sbx_domain_{uuid4().hex}"
    async with db_factory.begin() as session:
        await seed_template(session, sandbox_id=source)
        await clone_sandbox(session, source_id=source, sandbox_id=target)
    policies = load_policies(Path(__file__).resolve().parents[2] / "policies").policies
    return DomainRuntime(db_factory, policies), CustomerScope(
        sandbox_id=target, customer_id="cus_alice", actor_id="usr_alice"
    )
