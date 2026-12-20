"""Concurrency fixtures commit real data on independent connections and clean up their scopes."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest_asyncio
from sqlalchemy import delete

from relay.config import Settings
from relay.db.models import Sandbox
from relay.db.sandboxes import clone_sandbox, seed_template
from relay.db.session import create_engine, session_factory
from relay.domain.runtime import DomainRuntime
from relay.domain.types import CustomerScope
from relay.policy.loader import load_policies


@pytest_asyncio.fixture
async def bank() -> AsyncIterator[tuple[DomainRuntime, CustomerScope]]:
    """Use a connection pool, never the integration fixture's shared savepoint connection."""
    engine = create_engine(Settings())
    factory = session_factory(engine)
    source, target = f"sbx_race_source_{uuid4().hex}", f"sbx_race_{uuid4().hex}"
    try:
        async with factory.begin() as session:
            await seed_template(session, sandbox_id=source)
            await clone_sandbox(session, source_id=source, sandbox_id=target)
        policy = load_policies(Path(__file__).resolve().parents[2] / "policies").policies
        yield (
            DomainRuntime(factory, policy),
            CustomerScope(sandbox_id=target, customer_id="cus_alice", actor_id="usr_alice"),
        )
    finally:
        async with factory.begin() as session:
            # Delete only this test's explicitly named sandboxes, children before their source.
            await session.execute(delete(Sandbox).where(Sandbox.sandbox_id == target))
            await session.execute(delete(Sandbox).where(Sandbox.sandbox_id == source))
        await engine.dispose()
