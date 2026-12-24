"""Record exact customer/reviewer decisions and durable wake-ups in one transaction."""

import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Literal
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.db.domain_repository import DomainRepository
from relay.db.models import (
    AgentThread,
    ApprovalRequest,
    AuditLog,
    ConfirmationRequest,
    ResumeJob,
    ReviewRequest,
    User,
)
from relay.domain.errors import DomainError
from relay.domain.rules import text_value
from relay.domain.types import CustomerScope
from relay.policy.human import review_amount
from relay.policy.store import latest_decision, owned_thread, position, same_json
from relay.policy.types import GateDecision, GateFacts, ProposedAction

type RequestKind = Literal["confirmation", "approval"]


def request_model(kind: RequestKind) -> type[ConfirmationRequest] | type[ApprovalRequest]:
    """Select the trusted table without accepting arbitrary model names or SQL identifiers."""
    return ConfirmationRequest if kind == "confirmation" else ApprovalRequest


def request_id(kind: RequestKind, key: str) -> str:
    """Make request creation replay-safe using an ordinary deterministic database identifier."""
    return f"{'cfm' if kind == 'confirmation' else 'apr'}_{uuid5(NAMESPACE_URL, 'relay:' + kind + ':' + key).hex}"


class ReviewService:
    """Expose local listing and decisions; public authentication and queue leases arrive later."""

    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        *,
        on_decision: Callable[[AsyncSession, ReviewRequest], Awaitable[None]] | None = None,
    ) -> None:
        """Share the existing database pool without sharing transaction sessions."""
        self.factory = factory
        self.on_decision = on_decision

    async def prepare(
        self, action: ProposedAction, scope: CustomerScope, decision: GateDecision
    ) -> ReviewRequest:
        """Create the request before the interrupt node; a repeated preparation returns one row."""
        kind: RequestKind = "confirmation" if decision.needs == "confirmation" else "approval"
        model = request_model(kind)
        async with self.factory.begin() as session:
            repo = DomainRepository(session, scope)
            await repo.identity(write=True)
            thread = await owned_thread(repo, action.key)
            audit = await latest_decision(repo, action.key)
            if (
                thread.agent_config not in ("gate_hitl", "full")
                or audit is None
                or audit.actor != scope.actor_id
                or not same_json(audit.details.get("action"), action.model_dump(mode="json"))
                or not same_json(audit.details.get("decision"), decision.model_dump(mode="json"))
                or decision.verdict != "ask"
            ):
                raise DomainError("review_not_requested", "No matching policy review is pending")
            existing = await session.get(model, (scope.sandbox_id, request_id(kind, action.key)))
            if existing is not None:
                return existing
            values: dict[str, object] = dict(
                sandbox_id=scope.sandbox_id,
                id=request_id(kind, action.key),
                thread_id=thread.id,
                run_id=position(action.key).run_id,
                customer_id=scope.customer_id,
                idempotency_key=action.key,
                action=action.model_dump(mode="json"),
                amount_cents=review_amount(
                    action, GateFacts.model_validate_json(json.dumps(audit.details["facts"]))
                ),
                evidence=audit.details,
                status="pending",
            )
            if kind == "approval":
                values.update(
                    required_role=decision.needs, reasons=[hit.rule_id for hit in decision.reasons]
                )
            request = model(**values)
            session.add(request)
            session.add(
                AuditLog(
                    sandbox_id=scope.sandbox_id,
                    id=f"aud_{uuid4().hex}",
                    actor=scope.actor_id,
                    operation=f"{kind}.requested",
                    details={
                        "thread_id": thread.id,
                        "run_id": request.run_id,
                        "request_id": request.id,
                        "retry_key": action.key,
                        "action": request.action,
                    },
                )
            )
            await session.flush()
        return request

    async def confirm(
        self, scope: CustomerScope, confirmation_id: str, *, accepted: bool
    ) -> ConfirmationRequest:
        """Accept only an owned structured button event; never infer consent from chat text."""
        if type(accepted) is not bool:
            raise DomainError("invalid_input", "Confirmation must be a boolean event")
        async with self.factory.begin() as session:
            await DomainRepository(session, scope).identity(write=True)
            request = await session.scalar(
                select(ConfirmationRequest)
                .where(
                    ConfirmationRequest.sandbox_id == scope.sandbox_id,
                    ConfirmationRequest.id == confirmation_id,
                    ConfirmationRequest.customer_id == scope.customer_id,
                )
                .with_for_update()
            )
            if request is None:
                raise DomainError("not_found", "Confirmation not found")
            await self._record(
                session,
                request,
                "confirmation",
                scope.actor_id,
                "confirmed" if accepted else "rejected",
                "Customer confirmed the displayed action."
                if accepted
                else "Customer declined the displayed action.",
            )
        return request

    async def decide(
        self, sandbox_id: str, approval_id: str, actor_id: str, *, approved: bool, note: str
    ) -> ApprovalRequest:
        """Check reviewer role from the database and commit decision, audit and one resume job."""
        if type(approved) is not bool:
            raise DomainError("invalid_input", "Decision must be a boolean event")
        text_value(note, "decision_note", 2000)
        async with self.factory.begin() as session:
            preliminary = await session.get(ApprovalRequest, (sandbox_id, approval_id))
            if preliminary is None:
                raise DomainError("not_found", "Approval not found")
            thread = await session.get(AgentThread, (sandbox_id, preliminary.thread_id))
            if thread is None or thread.agent_config not in ("gate_hitl", "full"):
                raise DomainError("not_found", "Approval not found")
            await DomainRepository(
                session,
                CustomerScope(
                    sandbox_id=sandbox_id, customer_id=thread.customer_id, actor_id=thread.actor_id
                ),
            ).identity(write=True)
            request = await session.scalar(
                select(ApprovalRequest)
                .where(ApprovalRequest.sandbox_id == sandbox_id, ApprovalRequest.id == approval_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            assert request is not None
            actor = await session.get(User, (sandbox_id, actor_id))
            if actor is None or not (
                actor.role == "supervisor"
                or (actor.role == "approver" and request.required_role == "approver")
            ):
                raise DomainError("reviewer_forbidden", "This reviewer cannot decide this request")
            await self._record(
                session, request, "approval", actor_id, "approved" if approved else "rejected", note
            )
        return request

    async def _record(
        self,
        session: AsyncSession,
        request: ReviewRequest,
        kind: RequestKind,
        actor: str,
        status: str,
        note: str,
    ) -> None:
        if request.status != "pending":
            if request.status != status:
                raise DomainError(
                    "decision_conflict", "This request already has a different decision"
                )
            return
        request.status, request.decided_by, request.decided_at, request.decision_note = (
            status,
            actor,
            datetime.now(UTC),
            note,
        )
        session.add(
            AuditLog(
                sandbox_id=request.sandbox_id,
                id=f"aud_{uuid4().hex}",
                actor=actor,
                operation=f"{kind}.{status}",
                details={
                    "thread_id": request.thread_id,
                    "run_id": request.run_id,
                    "request_id": request.id,
                    "retry_key": request.idempotency_key,
                    "action": request.action,
                    "note": note,
                },
            )
        )
        session.add(
            ResumeJob(
                sandbox_id=request.sandbox_id,
                id=f"job_{uuid4().hex}",
                thread_id=request.thread_id,
                run_id=request.run_id,
                request_kind=kind,
                request_id=request.id,
                status="pending",
            )
        )
        await session.flush()

        if self.on_decision is not None:
            await self.on_decision(session, request)

    async def pending(self, sandbox_id: str, actor_id: str) -> list[ApprovalRequest]:
        """List only requests the stored reviewer role can decide in this sandbox."""
        async with self.factory() as session:
            actor = await session.get(User, (sandbox_id, actor_id))
            if actor is None or actor.role not in ("approver", "supervisor"):
                raise DomainError("reviewer_forbidden", "A reviewer identity is required")
            query = select(ApprovalRequest).where(
                ApprovalRequest.sandbox_id == sandbox_id, ApprovalRequest.status == "pending"
            )
            if actor.role == "approver":
                query = query.where(ApprovalRequest.required_role == "approver")
            return list(
                await session.scalars(
                    query.order_by(ApprovalRequest.created_at, ApprovalRequest.id)
                )
            )

    async def rejection(self, action: ProposedAction, scope: CustomerScope) -> bool:
        """Load recorded customer/reviewer refusal before considering another execution attempt."""
        async with self.factory() as session:
            for model in (ConfirmationRequest, ApprovalRequest):
                row = await session.scalar(
                    select(model).where(
                        model.sandbox_id == scope.sandbox_id,
                        model.customer_id == scope.customer_id,
                        model.idempotency_key == action.key,
                        model.status == "rejected",
                    )
                )
                if row is not None:
                    return True
        return False

    async def _owned_thread(
        self, session: AsyncSession, scope: CustomerScope, thread_id: str
    ) -> None:
        thread = await session.get(AgentThread, (scope.sandbox_id, thread_id))
        if thread is None or (thread.customer_id, thread.actor_id) != (
            scope.customer_id,
            scope.actor_id,
        ):
            raise DomainError("not_found", "Thread not found")

    async def wakeup(
        self, scope: CustomerScope, thread_id: str, run_id: str, waiting_id: str
    ) -> ResumeJob | None:
        """Only a committed decision's matching job can release a checkpoint interrupt."""
        async with self.factory() as session:
            await DomainRepository(session, scope).identity()
            await self._owned_thread(session, scope, thread_id)
            return await session.scalar(
                select(ResumeJob).where(
                    ResumeJob.sandbox_id == scope.sandbox_id,
                    ResumeJob.thread_id == thread_id,
                    ResumeJob.run_id == run_id,
                    ResumeJob.request_id == waiting_id,
                    ResumeJob.status == "pending",
                )
            )

    async def acknowledge(
        self, scope: CustomerScope, thread_id: str, waiting_id: str | None
    ) -> None:
        """Acknowledge only after durable graph progress; retain a decision for its current wait."""
        async with self.factory.begin() as session:
            await DomainRepository(session, scope).identity(write=True)
            await self._owned_thread(session, scope, thread_id)
            jobs = await session.scalars(
                select(ResumeJob).where(
                    ResumeJob.sandbox_id == scope.sandbox_id,
                    ResumeJob.thread_id == thread_id,
                    ResumeJob.status == "pending",
                )
            )
            for job in jobs:
                if job.request_id != waiting_id:
                    job.status, job.completed_at = "completed", datetime.now(UTC)


def confirmation_prompt(request: ReviewRequest) -> str:
    """Show the exact target and resolved amount without internal review thresholds or notes."""
    action = ProposedAction.model_validate_json(json.dumps(request.action))
    labels = {
        "issue_refund": "refund",
        "reverse_fee": "fee reversal",
        "open_dispute": "dispute",
        "lock_card": "card lock",
        "unlock_card": "card unlock",
    }
    target = next(
        (
            str(action.arguments[field])
            for field in ("charge_id", "fee_id", "card_id")
            if field in action.arguments
        ),
        "this request",
    )
    amount = (
        ""
        if request.amount_cents is None
        else f" of ${request.amount_cents // 100}.{request.amount_cents % 100:02d}"
    )
    return f"Please confirm the {labels.get(action.tool, 'action')}{amount} for {target} using the confirmation control."
