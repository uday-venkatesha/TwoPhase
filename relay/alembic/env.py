"""Run versioned migrations against the configured PostgreSQL database."""

import asyncio

from alembic import context
from alembic.autogenerate.api import AutogenContext
from pgvector.sqlalchemy import Vector
from sqlalchemy.engine import Connection

from relay.config import Settings
from relay.db.models import Base
from relay.db.session import create_engine
from relay.db.types import Cents, UTCDateTime
from relay.observability.logging import configure_logging

target_metadata = Base.metadata


def render_item(kind: str, item: object, autogen_context: AutogenContext) -> str | bool:
    """Freeze plain SQL types so old migrations never import changing application types."""
    if kind == "type" and isinstance(item, Cents):
        return "sa.BigInteger()"
    if kind == "type" and isinstance(item, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    if kind == "type" and isinstance(item, Vector):
        autogen_context.imports.add("from pgvector.sqlalchemy import Vector")
        return f"Vector({item.dim})"
    return False


def run_migrations_offline() -> None:
    """Emit SQL without opening a connection or reading credentials."""
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Apply revisions and compare models using the provided connection."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Open an async connection while Alembic performs its migration operations."""
    settings = Settings()
    configure_logging(settings)
    engine = create_engine(settings)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
