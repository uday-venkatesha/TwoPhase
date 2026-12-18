"""Run the deterministic template bootstrap with one database transaction."""

import asyncio

import structlog

from relay.config import Settings
from relay.db.models import Customer
from relay.db.repositories import Repository
from relay.db.sandboxes import seed_template
from relay.db.session import create_engine, session_factory
from relay.observability.logging import configure_logging


async def main() -> None:
    """Commit a complete template or roll back; repeated runs preserve existing rows."""
    settings = Settings()
    configure_logging(settings)
    engine = create_engine(settings)
    try:
        async with session_factory(engine).begin() as session:
            template = await seed_template(session)
            customers = await Repository(session, Customer, sandbox_id=template.sandbox_id).list()
            sandbox_id, seed_version, as_of = (
                template.sandbox_id,
                template.seed_version,
                template.as_of,
            )
        # Success is logged only after the transaction has committed.
        structlog.get_logger().info(
            "template.ready",
            sandbox_id=sandbox_id,
            seed_version=seed_version,
            customers=len(customers),
            as_of=as_of.isoformat(),
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
