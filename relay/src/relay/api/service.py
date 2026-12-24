"""Commit gateway intake and human controls before scheduling any model work."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.api.auth import Principal, Tokens
from relay.api.config import APISettings
from relay.api.errors import APIError
from relay.api.repository import ACTIVE, GatewayRepository, append_event, audit, message_digest
from relay.api.schemas import MessageInput
from relay.approvals.service import ReviewService, confirmation_prompt
from relay.db.domain_repository import DomainRepository
from relay.db.models import (
    AgentThread,
    ApprovalRequest,
    ConfirmationRequest,
    Message,
    ReviewRequest,
    Run,
    Sandbox,
    User,
)
from relay.db.sandboxes import clone_sandbox
from relay.llm.config import load_configuration
from relay.llm.types import JsonObject


class GatewayService:
    """Keep identity, idempotency and transaction boundaries independent of HTTP routing."""

    def __init__(self, settings: APISettings, factory: async_sessionmaker[AsyncSession]) -> None:
        """Reuse the pool, with a fresh session for each operation."""
        self.settings, self.factory = settings, factory
        self.tokens = Tokens(settings)
        self.models, _ = load_configuration(settings.project_dir)
        self.reviews = ReviewService(factory, on_decision=self._decision_event)

    async def bootstrap(self) -> JsonObject:
        """Create a fresh fictional bank; never issue credentials for a caller-selected scope."""
        sandbox_id = "sbx_api_" + uuid4().hex
        async with self.factory.begin() as session:
            await clone_sandbox(session, sandbox_id=sandbox_id)
            sandbox = await session.get(Sandbox, sandbox_id)
            assert sandbox is not None
            tokens: JsonObject = {}
            for role, user_id in (
                ("customer", "usr_alice"),
                ("approver", "usr_approver"),
                ("supervisor", "usr_supervisor"),
            ):
                user = await session.get(User, (sandbox_id, user_id))
                assert user is not None
                token = self.tokens.issue(user, sandbox)
                tokens[role] = token
            audit(session, self.tokens.decode(str(tokens["customer"])), "api.sandbox.created", {})
            return {
                "sandbox_id": sandbox_id,
                "expires_at": sandbox.expires_at.isoformat() if sandbox.expires_at else None,
                "tokens": tokens,
                "backend": self.settings.api_backend,
                "config": "full",
            }

    async def create_thread(self, actor: Principal, key: str) -> AgentThread:
        """Serialize customer intake and bind configuration on the server."""
        async with self.factory.begin() as session:
            await DomainRepository(session, actor.customer_scope()).identity(write=True)
            row = await session.scalar(
                select(AgentThread).where(
                    AgentThread.sandbox_id == actor.sandbox_id,
                    AgentThread.actor_id == actor.sub,
                    AgentThread.client_key == key,
                )
            )
            if row is not None:
                return row
            count = await session.scalar(
                select(func.count())
                .select_from(AgentThread)
                .where(
                    AgentThread.sandbox_id == actor.sandbox_id,
                    AgentThread.actor_id == actor.sub,
                )
            )
            if count is not None and count >= self.settings.api_max_runs_per_sandbox:
                raise APIError(409, "demo_limit", "This demo has reached its conversation limit")
            row = AgentThread(
                sandbox_id=actor.sandbox_id,
                id="thr_" + uuid4().hex,
                customer_id=actor.customer_id,
                actor_id=actor.sub,
                client_key=key,
                backend=self.settings.api_backend,
                agent_config="full",
                model_name="fake-alice-v1"
                if self.settings.api_backend == "fake"
                else self.models.agent.model,
            )
            session.add(row)
            audit(session, actor, "api.thread.created", {"thread_id": row.id})
            await session.flush()
            return row

    async def threads(self, actor: Principal) -> list[AgentThread]:
        """List only full-mode conversations owned by this authenticated customer."""
        actor.require("customer")
        async with self.factory() as session:
            return list(
                await session.scalars(
                    select(AgentThread)
                    .where(
                        AgentThread.sandbox_id == actor.sandbox_id,
                        AgentThread.customer_id == actor.customer_id,
                        AgentThread.actor_id == actor.sub,
                        AgentThread.agent_config == "full",
                        AgentThread.client_key.is_not(None),
                    )
                    .order_by(AgentThread.created_at, AgentThread.id)
                    .limit(100)
                )
            )

    async def thread(self, actor: Principal, thread_id: str) -> AgentThread:
        """Authorize before returning a conversation handle."""
        async with self.factory() as session:
            return await GatewayRepository(session, actor).thread(thread_id)

    async def messages(self, actor: Principal, thread_id: str) -> list[Message]:
        """Read chat history without returning private intake attachments."""
        async with self.factory() as session:
            return await GatewayRepository(session, actor).messages(thread_id)

    async def intake(self, actor: Principal, thread_id: str, key: str, value: MessageInput) -> Run:
        """Persist input, run, audit and first event atomically, once per request key."""
        async with self.factory.begin() as session:
            await DomainRepository(session, actor.customer_scope()).identity(write=True)
            await GatewayRepository(session, actor).thread(thread_id, lock=True)
            prior = await session.scalar(
                select(Message).where(
                    Message.sandbox_id == actor.sandbox_id,
                    Message.thread_id == thread_id,
                    Message.request_key == key,
                )
            )
            if prior is not None:
                if prior.request_digest != message_digest(value):
                    raise APIError(
                        409, "idempotency_conflict", "This key already has different input"
                    )
                run = await session.scalar(
                    select(Run).where(
                        Run.sandbox_id == actor.sandbox_id,
                        Run.message_id == prior.id,
                    )
                )
                assert run is not None
                return run
            active = await session.scalar(
                select(Run.id).where(
                    Run.sandbox_id == actor.sandbox_id,
                    Run.thread_id == thread_id,
                    Run.status.in_(ACTIVE),
                )
            )
            if active is not None:
                raise APIError(409, "run_pending", "Finish or resume the current run first")
            # A sandbox lock also makes the admission cap exact across different customers.
            sandbox = await session.scalar(
                select(Sandbox)
                .where(
                    Sandbox.sandbox_id == actor.sandbox_id,
                )
                .with_for_update()
            )
            if (
                sandbox is None
                or sandbox.expires_at is None
                or sandbox.expires_at <= datetime.now(UTC)
            ):
                raise APIError(401, "expired", "The demo session has expired")
            count = await session.scalar(
                select(func.count())
                .select_from(Run)
                .where(
                    Run.sandbox_id == actor.sandbox_id,
                )
            )
            if count is not None and count >= self.settings.api_max_runs_per_sandbox:
                raise APIError(409, "demo_limit", "This demo has reached its run limit")
            message = Message(
                sandbox_id=actor.sandbox_id,
                id="msg_" + uuid4().hex,
                thread_id=thread_id,
                customer_id=actor.customer_id,
                request_key=key,
                role="user",
                content=value.text,
                input_attachments=value.attachments,
                request_digest=message_digest(value),
            )
            session.add(message)
            await session.flush()
            run = Run(
                sandbox_id=actor.sandbox_id,
                id="run_" + uuid4().hex,
                thread_id=thread_id,
                customer_id=actor.customer_id,
                message_id=message.id,
                status="pending",
                event_sequence=0,
            )
            session.add(run)
            await append_event(session, run, "run.queued", {"status": "pending"})
            audit(
                session, actor, "api.message.accepted", {"thread_id": thread_id, "run_id": run.id}
            )
            return run

    async def run(self, actor: Principal, run_id: str) -> Run:
        """Load only this customer's run."""
        async with self.factory() as session:
            return await GatewayRepository(session, actor).run(run_id)

    async def resume(self, actor: Principal, run_id: str) -> Run:
        """Publish recovery admission before returning 202, so the old failure is not current."""
        async with self.factory.begin() as session:
            row = await GatewayRepository(session, actor).run(run_id, lock=True)
            if row.status == "failed":
                row.status, row.error_code = "pending", None
                await append_event(session, row, "run.requeued", {"status": "pending"})
                audit(session, actor, "api.run.requeued", {"run_id": run_id})
            return row

    async def confirmation(self, actor: Principal, confirmation_id: str) -> JsonObject:
        """Expose an exact structured control only after checking its owning API run."""
        actor.require("customer")
        async with self.factory() as session:
            row = await session.get(ConfirmationRequest, (actor.sandbox_id, confirmation_id))
            if row is None or row.customer_id != actor.customer_id:
                raise APIError(404, "not_found", "Confirmation not found")
            run = await GatewayRepository(session, actor).run(row.run_id)
            if row.status == "pending" and run.waiting_id != row.id:
                raise APIError(409, "control_not_ready", "The confirmation is not ready yet")
            return {
                "id": row.id,
                "run_id": row.run_id,
                "status": row.status,
                "prompt": confirmation_prompt(row),
                "amount_cents": row.amount_cents,
            }

    async def confirm(self, actor: Principal, confirmation_id: str, accepted: bool) -> str:
        """Use the existing atomic decision, audit and wake-up transaction."""
        await self.confirmation(actor, confirmation_id)
        row = await self.reviews.confirm(actor.customer_scope(), confirmation_id, accepted=accepted)
        return row.run_id

    async def approvals(self, actor: Principal) -> list[ApprovalRequest]:
        """Restrict the review queue to published API waits and the reviewer's role."""
        actor.require("approver", "supervisor")
        async with self.factory() as session:
            query = (
                select(ApprovalRequest)
                .join(
                    Run,
                    (
                        (Run.sandbox_id == ApprovalRequest.sandbox_id)
                        & (Run.id == ApprovalRequest.run_id)
                    ),
                )
                .where(
                    ApprovalRequest.sandbox_id == actor.sandbox_id,
                    ApprovalRequest.status == "pending",
                    Run.waiting_id == ApprovalRequest.id,
                    Run.status == "awaiting_approval",
                )
            )
            if actor.role == "approver":
                query = query.where(ApprovalRequest.required_role == "approver")
            return list(
                await session.scalars(
                    query.order_by(ApprovalRequest.created_at, ApprovalRequest.id).limit(100)
                )
            )

    async def approval(self, actor: Principal, approval_id: str) -> ApprovalRequest:
        """Return absent and foreign-sandbox requests identically; roles are checked first."""
        actor.require("approver", "supervisor")
        async with self.factory() as session:
            row = await session.get(ApprovalRequest, (actor.sandbox_id, approval_id))
            run = await session.get(Run, (actor.sandbox_id, row.run_id)) if row else None
            if row is None or run is None:
                raise APIError(404, "not_found", "Approval not found")
            if actor.role != "supervisor" and row.required_role != "approver":
                raise APIError(403, "forbidden", "This request requires a supervisor")
            if row.status == "pending" and run.waiting_id != row.id:
                raise APIError(409, "control_not_ready", "The approval is not ready yet")
            return row

    async def decide(self, actor: Principal, approval_id: str, approved: bool, note: str) -> str:
        """Record approval before the route schedules the customer-owned run."""
        await self.approval(actor, approval_id)
        row = await self.reviews.decide(
            actor.sandbox_id, approval_id, actor.sub, approved=approved, note=note
        )
        return row.run_id

    async def _decision_event(self, session: AsyncSession, request: ReviewRequest) -> None:
        run = await session.scalar(
            select(Run)
            .where(
                Run.sandbox_id == request.sandbox_id,
                Run.id == request.run_id,
            )
            .with_for_update()
        )
        if (
            run is None
            or run.waiting_id != request.id
            or run.status
            not in (
                "awaiting_confirmation",
                "awaiting_approval",
            )
        ):
            raise APIError(409, "control_not_ready", "The requested control is not ready")
        run.status = "pending"
        kind = "confirmation" if isinstance(request, ConfirmationRequest) else "approval"
        await append_event(
            session, run, kind + ".recorded", {"request_id": request.id, "status": request.status}
        )

    async def metrics(self, actor: Principal) -> JsonObject:
        """Expose scope-local operational counts only to a trusted administrator."""
        actor.require("admin")
        async with self.factory() as session:
            rows = await session.execute(
                select(Run.status, func.count(), func.sum(Run.cost_nano_usd))
                .where(
                    Run.sandbox_id == actor.sandbox_id,
                )
                .group_by(Run.status)
            )
            return {"runs": {status: count for status, count, _ in rows}}
