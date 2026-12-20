"""Administrative template creation and isolated copying, outside model-facing tools."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from relay.db.fixtures import SCENARIO_TIME, SEED_VERSION, TEMPLATE_ID, build_dataset
from relay.db.models import BUSINESS_MODELS, AuditLog, Sandbox
from relay.db.repositories import Repository, validate_sandbox_id


def _require_transaction(session: AsyncSession) -> None:
    if not session.in_transaction():
        raise ValueError("sandbox provisioning requires an explicit transaction")


async def seed_template(session: AsyncSession, *, sandbox_id: str = TEMPLATE_ID) -> Sandbox:
    """Create one complete template atomically, or return the existing matching version."""
    _require_transaction(session)
    validate_sandbox_id(sandbox_id)
    # Serialize competing bootstrap attempts even before the sandbox row exists.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_name, 0))"),
        {"lock_name": f"relay:seed:{sandbox_id}"},
    )
    existing = await session.get(Sandbox, sandbox_id)
    if existing is not None:
        if not existing.is_template or existing.seed_version != SEED_VERSION:
            raise ValueError("sandbox already exists with a different purpose or seed version")
        return existing
    template = Sandbox(
        sandbox_id=sandbox_id,
        label="Fernpay template",
        is_template=True,
        seed_version=SEED_VERSION,
        as_of=SCENARIO_TIME,
        source_sandbox_id=None,
        created_at=SCENARIO_TIME,
        expires_at=None,
    )
    session.add(template)
    await session.flush()
    dataset = build_dataset(sandbox_id)
    counts: dict[str, object] = {}
    for model in BUSINESS_MODELS:
        session.add_all(dataset[model])
        await session.flush()
        counts[model.__tablename__] = len(dataset[model])
    session.add(
        AuditLog(
            sandbox_id=sandbox_id,
            id="aud_template_seed",
            actor="system:bootstrap",
            operation="template.seed",
            details={"seed_version": SEED_VERSION, "rows": counts},
            created_at=SCENARIO_TIME,
        )
    )
    await session.flush()
    return template


async def clone_sandbox(
    session: AsyncSession,
    *,
    sandbox_id: str,
    source_id: str = TEMPLATE_ID,
    now: datetime | None = None,
) -> Sandbox:
    """Copy business rows and relationships in the caller's single transaction.

    IDs stay local to each sandbox. A target collision raises instead of sharing an
    existing visitor's data. Historical audit events are not impersonated: the copy
    receives its own provisioning event with the source and row counts.
    """
    _require_transaction(session)
    validate_sandbox_id(sandbox_id)
    validate_sandbox_id(source_id)
    if await session.get(Sandbox, sandbox_id) is not None:
        raise ValueError("target sandbox already exists")
    source = await session.get(Sandbox, source_id)
    if source is None or not source.is_template:
        raise ValueError("source must be an existing template sandbox")
    instant = now if now is not None else datetime.now(UTC)
    target = Sandbox(
        sandbox_id=sandbox_id,
        label="Fernpay demo",
        is_template=False,
        seed_version=source.seed_version,
        as_of=source.as_of,
        source_sandbox_id=source_id,
        created_at=instant,
        expires_at=instant + timedelta(hours=24),
    )
    session.add(target)
    await session.flush()
    counts: dict[str, object] = {}
    for model in BUSINESS_MODELS:
        originals = await Repository(session, model, sandbox_id=source_id).list()
        for row in originals:
            values = {
                column.key: deepcopy(getattr(row, column.key)) for column in model.__table__.columns
            }
            values["sandbox_id"] = sandbox_id
            session.add(model(**values))
        await session.flush()
        counts[model.__tablename__] = len(originals)
    session.add(
        AuditLog(
            sandbox_id=sandbox_id,
            id="aud_sandbox_clone",
            actor="system:bootstrap",
            operation="sandbox.clone",
            details={"source_sandbox_id": source_id, "rows": counts},
            created_at=instant,
        )
    )
    await session.flush()
    return target
