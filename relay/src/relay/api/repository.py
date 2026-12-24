"""Scope every gateway query and append events while holding the run's row lock."""

import hashlib
import json
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from relay.api.auth import Principal
from relay.api.errors import APIError
from relay.api.schemas import MessageInput
from relay.db.models import AgentThread, AuditLog, Message, Run, RunEvent
from relay.llm.types import JsonObject

ACTIVE = ("pending", "running", "awaiting_confirmation", "awaiting_approval", "failed")
TERMINAL = ("complete", "limited")


def message_digest(value: MessageInput) -> str:
    """Compare retried intake after private attachments have been cleared."""
    return hashlib.sha256(
        json.dumps(
            value.model_dump(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


class GatewayRepository:
    """Require verified identity at construction so request parameters cannot choose a tenant."""

    def __init__(self, session: AsyncSession, actor: Principal) -> None:
        """Bind this transaction to the authenticated principal."""
        self.session, self.actor = session, actor

    async def thread(self, thread_id: str, *, lock: bool = False) -> AgentThread:
        """Use the same response for absent, foreign-tenant and foreign-customer threads."""
        self.actor.require("customer")
        query = select(AgentThread).where(
            AgentThread.sandbox_id == self.actor.sandbox_id,
            AgentThread.id == thread_id,
            AgentThread.customer_id == self.actor.customer_id,
            AgentThread.actor_id == self.actor.sub,
            AgentThread.agent_config == "full",
        )
        row = await self.session.scalar(query.with_for_update() if lock else query)
        if row is None:
            raise APIError(404, "not_found", "Thread not found")
        return row

    async def run(self, run_id: str, *, lock: bool = False) -> Run:
        """Keep run details and event cursors restricted to their customer."""
        self.actor.require("customer")
        query = select(Run).where(
            Run.sandbox_id == self.actor.sandbox_id,
            Run.id == run_id,
            Run.customer_id == self.actor.customer_id,
        )
        row = await self.session.scalar(query.with_for_update() if lock else query)
        if row is None:
            raise APIError(404, "not_found", "Run not found")
        await self.thread(row.thread_id)
        return row

    async def messages(self, thread_id: str) -> list[Message]:
        """Return bounded ordered history only after checking the owning thread."""
        await self.thread(thread_id)
        return list(
            await self.session.scalars(
                select(Message)
                .where(
                    Message.sandbox_id == self.actor.sandbox_id,
                    Message.thread_id == thread_id,
                    Message.customer_id == self.actor.customer_id,
                )
                .order_by(Message.created_at, Message.id)
                .limit(200)
            )
        )

    async def events(self, run_id: str, after: int) -> tuple[Run, list[RunEvent]]:
        """Read a fresh committed page; a stream never holds a database transaction open."""
        run = await self.run(run_id)
        rows = list(
            await self.session.scalars(
                select(RunEvent)
                .where(
                    RunEvent.sandbox_id == self.actor.sandbox_id,
                    RunEvent.run_id == run_id,
                    RunEvent.customer_id == self.actor.customer_id,
                    RunEvent.sequence > after,
                )
                .order_by(RunEvent.sequence)
                .limit(100)
            )
        )
        return run, rows


async def append_event(session: AsyncSession, run: Run, kind: str, payload: JsonObject) -> RunEvent:
    """Append under the caller's run row lock; the counter and event commit together."""
    run.event_sequence += 1
    event = RunEvent(
        sandbox_id=run.sandbox_id,
        id="evt_" + uuid4().hex,
        run_id=run.id,
        customer_id=run.customer_id,
        sequence=run.event_sequence,
        kind=kind,
        payload=payload,
    )
    session.add(event)
    await session.flush()
    return event


def audit(session: AsyncSession, actor: Principal, operation: str, details: JsonObject) -> None:
    """Keep administrative API writes auditable without copying messages or tokens."""
    session.add(
        AuditLog(
            sandbox_id=actor.sandbox_id,
            id="aud_" + uuid4().hex,
            actor=actor.sub,
            operation=operation,
            details=details,
        )
    )
