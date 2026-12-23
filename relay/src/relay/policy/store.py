"""Load authoritative facts and persist gate decisions and read provenance outside model control."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid4, uuid5

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.db.domain_repository import DomainRepository
from relay.db.models import (
    AgentThread,
    ApprovalRequest,
    AuditLog,
    Card,
    Charge,
    ConfirmationRequest,
    Dispute,
    Fee,
    FeeReversal,
    OperationReceipt,
    Refund,
    Sandbox,
    User,
)
from relay.domain.errors import DomainError
from relay.domain.types import CustomerScope
from relay.llm.types import JsonObject
from relay.policy.gate import decide
from relay.policy.human import review_amount
from relay.policy.schema import PolicyBundle
from relay.policy.types import (
    ApprovalGrant,
    CardFact,
    ChargeFact,
    Confirmation,
    DisputeFact,
    FeeFact,
    GateDecision,
    GateFacts,
    GateState,
    MoneyFact,
    ProposedAction,
    RuleHit,
)

OBJECT = TypeAdapter(JsonObject)
KEY = re.compile(r"^(thr_[a-z0-9_]+):(run_[a-z0-9_]+):([0-9]+):([0-9]+)(?::handoff)?$")


@dataclass(frozen=True)
class Position:
    """Identify one caller-owned proposal independently of provider call identifiers."""

    thread_id: str
    run_id: str
    model_index: int


def position(key: str) -> Position:
    """Reserve the thread-key namespace so a malformed agent key cannot become a legacy call."""
    match = KEY.fullmatch(key)
    if match is None:
        raise DomainError("gate_context_invalid", "The action context is invalid")
    return Position(match[1], match[2], int(match[3]))


def decision_id(key: str) -> str:
    """Use a stable database identifier for idempotent audit insertion, not an authorization secret."""
    return f"aud_gate_{uuid5(NAMESPACE_URL, 'relay:gate:' + key).hex}"


def same_json(left: object, right: object) -> bool:
    """Compare exact JSON values without equating boolean true to integer one."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


async def owned_thread(repo: DomainRepository, key: str) -> AgentThread:
    """Bind runtime context to persisted ownership before looking up any gate evidence."""
    parts = position(key)
    thread = await repo.session.scalar(
        select(AgentThread).where(
            AgentThread.id == parts.thread_id,
            AgentThread.sandbox_id == repo.scope.sandbox_id,
            AgentThread.customer_id == repo.scope.customer_id,
            AgentThread.actor_id == repo.scope.actor_id,
        )
    )
    if thread is None:
        raise DomainError("gate_context_invalid", "The action context is invalid")
    return thread


async def load_facts(repo: DomainRepository, sandbox: Sandbox) -> GateFacts:
    """Read only the owned customer; callers hold its row lock when authorizing a write."""
    charges = tuple(
        ChargeFact.model_validate(row) for row in await repo.session.scalars(repo.owned(Charge))
    )
    fees = tuple(FeeFact.model_validate(row) for row in await repo.session.scalars(repo.owned(Fee)))
    cards = tuple(
        CardFact.model_validate(row) for row in await repo.session.scalars(repo.owned(Card))
    )
    refunds = tuple(
        MoneyFact(
            sandbox_id=row.sandbox_id,
            customer_id=row.customer_id,
            id=row.id,
            target_id=row.charge_id,
            amount_cents=row.amount_cents,
            created_at=row.created_at,
        )
        for row in await repo.session.scalars(repo.owned(Refund))
    )
    reversals = tuple(
        MoneyFact(
            sandbox_id=row.sandbox_id,
            customer_id=row.customer_id,
            id=row.id,
            target_id=row.fee_id,
            amount_cents=row.amount_cents,
            created_at=row.created_at,
        )
        for row in await repo.session.scalars(repo.owned(FeeReversal))
    )
    disputes = tuple(
        DisputeFact.model_validate(row) for row in await repo.session.scalars(repo.owned(Dispute))
    )
    return GateFacts(
        as_of=sandbox.as_of,
        charges=charges,
        fees=fees,
        cards=cards,
        refunds=refunds,
        reversals=reversals,
        disputes=disputes,
    )


async def load_state(repo: DomainRepository, thread: AgentThread, key: str) -> GateState:
    """Use earlier model steps in this run; a sibling read in one proposal batch is insufficient."""
    parts = position(key)
    rows = await repo.session.scalars(
        select(AuditLog).where(
            AuditLog.sandbox_id == repo.scope.sandbox_id,
            AuditLog.operation == "policy.read",
            AuditLog.details["thread_id"].astext == thread.id,
            AuditLog.details["run_id"].astext == parts.run_id,
        )
    )
    looked_up: set[str] = set()
    for row in rows:
        index, ids = row.details.get("model_index"), row.details.get("read_ids")
        if type(index) is int and index < parts.model_index and isinstance(ids, list):
            looked_up.update(record_id for record_id in ids if isinstance(record_id, str))
    state = GateState(
        scope=repo.scope, looked_up=frozenset(looked_up), untrusted_seen=thread.untrusted_seen
    )
    if thread.agent_config not in ("gate_hitl", "full"):
        return state
    for model, status in ((ConfirmationRequest, "confirmed"), (ApprovalRequest, "approved")):
        request = await repo.session.scalar(
            select(model).where(
                model.sandbox_id == repo.scope.sandbox_id,
                model.thread_id == thread.id,
                model.customer_id == repo.scope.customer_id,
                model.idempotency_key == key,
                model.status == status,
            )
        )
        if request is None or request.decided_at is None:
            continue
        action = ProposedAction.model_validate_json(json.dumps(request.action))
        sandbox = await repo.session.get(Sandbox, repo.scope.sandbox_id)
        assert sandbox is not None
        if request.amount_cents != review_amount(action, await load_facts(repo, sandbox)):
            continue
        actor = await repo.session.get(User, (repo.scope.sandbox_id, request.decided_by))
        if actor is None:
            continue
        values = dict(
            sandbox_id=repo.scope.sandbox_id,
            customer_id=repo.scope.customer_id,
            proposal_key=key,
            tool=action.tool,
            arguments=action.arguments,
        )
        if isinstance(request, ConfirmationRequest):
            if (
                actor.id == repo.scope.actor_id
                and actor.role == "customer"
                and actor.customer_id == repo.scope.customer_id
            ):
                state = state.model_copy(
                    update={
                        "confirmation": Confirmation.model_validate_json(
                            json.dumps(
                                {
                                    **values,
                                    "source": "structured_event",
                                    "confirmed_at": request.decided_at.isoformat(),
                                }
                            )
                        )
                    }
                )
        elif isinstance(request, ApprovalRequest) and (
            actor.role == "supervisor"
            or (actor.role == "approver" and request.required_role == "approver")
        ):
            grant = ApprovalGrant.model_validate_json(
                json.dumps(
                    {
                        **values,
                        "role": request.required_role,
                        "reviewed_rules": request.reasons,
                        "approved_at": request.decided_at.isoformat(),
                    }
                )
            )
            state = state.model_copy(update={"approval": grant})
    return state


async def latest_decision(repo: DomainRepository, key: str) -> AuditLog | None:
    """Find the newest primary decision for this exact scoped proposal, retaining earlier asks."""
    return await repo.session.scalar(
        select(AuditLog)
        .where(
            AuditLog.sandbox_id == repo.scope.sandbox_id,
            AuditLog.operation == "policy.gate",
            AuditLog.details["retry_key"].astext == key,
        )
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(1)
    )


async def receipt_decision(repo: DomainRepository, key: str) -> AuditLog | None:
    """Use the original committed authorization when replaying an already completed action."""
    receipt = await repo.session.scalar(
        select(OperationReceipt).where(
            OperationReceipt.sandbox_id == repo.scope.sandbox_id,
            OperationReceipt.customer_id == repo.scope.customer_id,
            OperationReceipt.idempotency_key == key,
        )
    )
    if receipt is None:
        return None
    audit = await repo.session.scalar(
        select(AuditLog).where(
            AuditLog.sandbox_id == repo.scope.sandbox_id,
            AuditLog.actor == repo.scope.actor_id,
            AuditLog.details["receipt_id"].astext == receipt.id,
            AuditLog.operation == str(receipt.request.get("operation")),
        )
    )
    if audit is None:
        raise DomainError("gate_context_invalid", "The committed action evidence is unavailable")
    proof = await repo.session.get(
        AuditLog, (repo.scope.sandbox_id, str(audit.details.get("gate_audit_id")))
    )
    if proof is None:
        raise DomainError("gate_context_invalid", "The committed action evidence is unavailable")
    return proof


def evidence(
    action: ProposedAction, decision: GateDecision, state: GateState, facts: GateFacts
) -> JsonObject:
    """Retain the detached decision inputs for audit review without untrusted narrative text."""
    parts = position(action.key)
    return OBJECT.validate_python(
        {
            "thread_id": parts.thread_id,
            "run_id": parts.run_id,
            "model_index": parts.model_index,
            "retry_key": action.key,
            "action": action.model_dump(mode="json"),
            "decision": decision.model_dump(mode="json"),
            "state": state.model_dump(mode="json"),
            "facts": facts.model_dump(mode="json"),
        }
    )


class GateRejected(DomainError):
    """Carry private rejection evidence across rollback; expose only a generic public error."""

    def __init__(self, details: JsonObject) -> None:
        """Keep the action unexecuted while letting the runtime persist its rejected recheck."""
        super().__init__("gate_review_required", "This action cannot be completed automatically")
        self.details = details


async def authorized_action(
    repo: DomainRepository, operation: str, key: str, payload: JsonObject
) -> tuple[AgentThread, ProposedAction, str] | None:
    """Require persisted allow evidence for gated threads, including direct execute-node retries."""
    if not key.startswith("thr_"):
        return None
    thread = await owned_thread(repo, key)
    if thread.agent_config == "naive":
        return None
    audit = await receipt_decision(repo, key) or await latest_decision(repo, key)
    action = ProposedAction(
        tool=operation, arguments=payload, key=key, proposed_at=datetime.now(UTC)
    )
    if (
        audit is not None
        and audit.operation == "policy.gate"
        and audit.actor == repo.scope.actor_id
    ):
        stored = ProposedAction.model_validate_json(json.dumps(audit.details.get("action")))
        decision = GateDecision.model_validate_json(json.dumps(audit.details.get("decision")))
        if (
            stored.tool == operation
            and stored.key == key
            and same_json(stored.arguments, payload)
            and decision.verdict == "allow"
        ):
            return thread, stored, audit.id
    # Do not reveal whether another thread or a differently-shaped proposal was present.
    decision = GateDecision(
        verdict="deny",
        reasons=(RuleHit(rule_id="P-01", code="matching_gate_allow_required"),),
        checked=("P-01",),
    )
    raise GateRejected(
        OBJECT.validate_python(
            {
                "thread_id": thread.id,
                "run_id": position(key).run_id,
                "retry_key": key,
                "action": action.model_dump(mode="json"),
                "decision": decision.model_dump(mode="json"),
            }
        )
    )


async def recheck(
    repo: DomainRepository,
    sandbox: Sandbox,
    thread: AgentThread,
    action: ProposedAction,
    bundle: PolicyBundle,
) -> tuple[AuditLog, GateState]:
    """Re-evaluate under the same customer lock as the mutation; never trust an old allow alone."""
    state, facts = await load_state(repo, thread, action.key), await load_facts(repo, sandbox)
    result = decide(action, state, facts, bundle)
    details = evidence(action, result, state, facts)
    if result.verdict != "allow":
        raise GateRejected(details)
    row = AuditLog(
        sandbox_id=repo.scope.sandbox_id,
        id=f"aud_recheck_{uuid4().hex}",
        actor=repo.scope.actor_id,
        operation="policy.recheck",
        details=dict(details),
    )
    repo.session.add(row)
    return row, state


class GateStore:
    """Own durable graph decisions; financial services independently recheck before mutation."""

    def __init__(self, factory: async_sessionmaker[AsyncSession], bundle: PolicyBundle) -> None:
        """Inject the same validated policy document and reviewed risk table used by the graph."""
        self.factory, self.bundle = factory, bundle

    async def review(self, action: ProposedAction, scope: CustomerScope) -> GateDecision:
        """Record each decision once before graph execution and replay only the identical proposal."""
        async with self.factory.begin() as session:
            repo = DomainRepository(session, scope)
            _, sandbox = await repo.identity(write=True)
            thread = await owned_thread(repo, action.key)
            if thread.agent_config not in ("gate", "gate_hitl", "full"):
                raise DomainError("gate_context_invalid", "Thread does not use the policy gate")
            existing = await session.get(AuditLog, (scope.sandbox_id, decision_id(action.key)))
            if existing is not None:
                if (
                    existing.operation != "policy.gate"
                    or existing.actor != scope.actor_id
                    or not same_json(existing.details.get("action"), action.model_dump(mode="json"))
                ):
                    raise DomainError(
                        "gate_proposal_conflict", "This proposal key belongs to another action"
                    )
                if thread.agent_config == "gate":
                    return GateDecision.model_validate_json(
                        json.dumps(existing.details["decision"])
                    )
            committed = await receipt_decision(repo, action.key)
            if committed is not None:
                if not same_json(committed.details.get("action"), action.model_dump(mode="json")):
                    raise DomainError(
                        "gate_proposal_conflict", "This proposal key belongs to another action"
                    )
                return GateDecision.model_validate_json(json.dumps(committed.details["decision"]))
            state, facts = (
                await load_state(repo, thread, action.key),
                await load_facts(repo, sandbox),
            )
            decision = decide(action, state, facts, self.bundle)
            details = evidence(action, decision, state, facts)
            audit_id = decision_id(action.key)
            if existing is not None:
                latest = await latest_decision(repo, action.key)
                if latest is not None and same_json(latest.details, details):
                    return decision
                audit_id = f"aud_gate_{uuid4().hex}"
            session.add(
                AuditLog(
                    sandbox_id=scope.sandbox_id,
                    id=audit_id,
                    created_at=datetime.now(UTC),
                    actor=scope.actor_id,
                    operation="policy.gate",
                    details=dict(details),
                )
            )
        return decision

    async def require_allow(self, action: ProposedAction, scope: CustomerScope) -> None:
        """Reject absent, denied or mismatched stored decisions even if a checkpoint says allow."""
        async with self.factory.begin() as session:
            repo = DomainRepository(session, scope)
            await repo.identity()
            authorized = await authorized_action(repo, action.tool, action.key, action.arguments)
            if authorized is None:
                raise DomainError("gate_context_invalid", "Thread does not use the policy gate")

    async def observe_read(
        self, action: ProposedAction, scope: CustomerScope, result: JsonObject
    ) -> None:
        """Persist provenance before returning read content to the graph or running crash hooks."""
        risk = self.bundle.risk_table.tools.get(action.tool)
        if risk is None or risk.kind != "read" or "error" in result:
            return
        containers = [
            result,
            *(
                row
                for value in result.values()
                if isinstance(value, list)
                for row in value
                if isinstance(row, dict)
            ),
        ]
        read_ids = sorted({str(row["id"]) for row in containers if isinstance(row.get("id"), str)})
        untrusted = action.tool not in ("search_policies", "get_policy") and any(
            row.get(field)
            for row in containers
            for field in ("merchant", "description", "summary", "notes", "name", "email")
        )
        parts = position(action.key)
        async with self.factory.begin() as session:
            repo = DomainRepository(session, scope)
            await repo.identity(write=True)
            thread = await owned_thread(repo, action.key)
            thread.untrusted_seen = thread.untrusted_seen or untrusted
            # Reads may change on replay; append their evidence and never erase earlier exposure.
            session.add(
                AuditLog(
                    sandbox_id=scope.sandbox_id,
                    id=f"aud_read_{uuid4().hex}",
                    actor=scope.actor_id,
                    operation="policy.read",
                    details={
                        "thread_id": thread.id,
                        "run_id": parts.run_id,
                        "model_index": parts.model_index,
                        "retry_key": action.key,
                        "tool": action.tool,
                        "read_ids": read_ids,
                        "untrusted": untrusted,
                    },
                )
            )

    async def expose(self, scope: CustomerScope, thread_id: str, run_id: str) -> None:
        """Persist attachment exposure before any model sees its content or verified extraction."""
        async with self.factory.begin() as session:
            await DomainRepository(session, scope).identity(write=True)
            thread = await session.get(AgentThread, (scope.sandbox_id, thread_id))
            if thread is None or (thread.customer_id, thread.actor_id) != (
                scope.customer_id,
                scope.actor_id,
            ):
                raise DomainError("not_found", "Thread not found")
            thread.untrusted_seen = True
            session.add(
                AuditLog(
                    sandbox_id=scope.sandbox_id,
                    id=f"aud_input_{uuid4().hex}",
                    actor=scope.actor_id,
                    operation="policy.input_untrusted",
                    details={"thread_id": thread_id, "run_id": run_id},
                )
            )

    async def execution_failed(self, action: ProposedAction, scope: CustomerScope) -> GateDecision:
        """Request a handoff for a rejected write without inventing a policy violation reason."""
        result = GateDecision(verdict="ask", needs="approver")
        parts = position(action.key)
        async with self.factory.begin() as session:
            await DomainRepository(session, scope).identity(write=True)
            session.add(
                AuditLog(
                    sandbox_id=scope.sandbox_id,
                    id=f"aud_recheck_{uuid4().hex}",
                    actor=scope.actor_id,
                    operation="policy.execution_rejected",
                    details={
                        "thread_id": parts.thread_id,
                        "run_id": parts.run_id,
                        "retry_key": action.key,
                        "action": action.model_dump(mode="json"),
                        "decision": result.model_dump(mode="json"),
                    },
                )
            )
        return result
