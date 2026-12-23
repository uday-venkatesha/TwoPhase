"""Verify exact approvals, atomic wake-ups and fresh execution checks against real services."""

import asyncio

import pytest
from sqlalchemy import select

from evals.fixtures import snapshot
from relay.approvals.service import ReviewService
from relay.db.models import ApprovalRequest, AuditLog, Card, ConfirmationRequest, ResumeJob
from relay.domain.errors import DomainError
from relay.policy.loader import load_policies
from relay.policy.store import GateStore
from tests.concurrency.test_agent_recovery import PROJECT, environment, refund_facts
from tests.concurrency.test_gate_execution import dispatch, proposal

pytestmark = [pytest.mark.integration, pytest.mark.concurrency, pytest.mark.asyncio]


async def prepare_refund(store, thread, tools):
    """Read a real charge, record the proposal, and request exact customer confirmation."""
    gate = GateStore(store.factory, load_policies(PROJECT / "policies"))
    reviews = ReviewService(store.factory)
    action = proposal(thread, "get_charge", {"charge_id": "ch_alice_2"}, index=0)
    await gate.review(action, store.scope(thread))
    await gate.observe_read(
        action, store.scope(thread), await dispatch(tools, store, thread, action)
    )
    action = proposal(
        thread,
        "issue_refund",
        {"charge_id": "ch_alice_2", "amount_cents": 24000, "reason": "duplicate_charge"},
    )
    decision = await gate.review(action, store.scope(thread))
    assert decision.needs == "confirmation"
    confirmation = await reviews.prepare(action, store.scope(thread), decision)
    return gate, reviews, action, confirmation


async def test_confirm_approve_and_twenty_retries_make_one_refund(tmp_path):
    """Duplicate decisions produce one job per wait and concurrent execution reuses one receipt."""
    async with environment(tmp_path, "gate_hitl") as (_, store, thread, tools, _, _):
        gate, reviews, action, confirmation = await prepare_refund(store, thread, tools)
        scope = store.scope(thread)
        assert (
            await reviews.prepare(action, scope, await gate.review(action, scope))
        ).id == confirmation.id
        await reviews.confirm(scope, confirmation.id, accepted=True)
        await reviews.confirm(scope, confirmation.id, accepted=True)
        decision = await gate.review(action, scope)
        assert decision.needs == "approver" and {hit.rule_id for hit in decision.reasons} == {
            "P-06",
            "P-07",
        }
        approval = await reviews.prepare(action, scope, decision)
        assert [row.id for row in await reviews.pending(scope.sandbox_id, "usr_approver")] == [
            approval.id
        ]
        await asyncio.gather(
            *(
                reviews.decide(
                    scope.sandbox_id,
                    approval.id,
                    "usr_approver",
                    approved=True,
                    note="Reviewed the exact duplicate.",
                )
                for _ in range(20)
            )
        )
        assert (await gate.review(action, scope)).verdict == "allow"
        results = await asyncio.gather(*(dispatch(tools, store, thread, action) for _ in range(10)))
        assert all(result == results[0] for result in results) and "error" not in results[0]
        refunds, audits = await refund_facts(store, thread)
        assert len(refunds) == audits == 1
        assert (await gate.review(action, scope)).verdict == "allow"
        assert await dispatch(tools, store, thread, action) == results[0]
        async with store.factory() as session:
            jobs = list(
                await session.scalars(
                    select(ResumeJob).where(ResumeJob.sandbox_id == scope.sandbox_id)
                )
            )
            assert len(jobs) == 2 and {job.request_kind for job in jobs} == {
                "confirmation",
                "approval",
            }
            decisions = list(
                await session.scalars(
                    select(AuditLog).where(
                        AuditLog.sandbox_id == scope.sandbox_id,
                        AuditLog.operation == "approval.approved",
                    )
                )
            )
            assert len(decisions) == 1
        with pytest.raises(DomainError, match="different decision"):
            await reviews.decide(
                scope.sandbox_id, approval.id, "usr_approver", approved=False, note="Changed mind"
            )


async def test_failure_after_decision_flush_rolls_back_decision_audit_and_job(
    tmp_path, monkeypatch
):
    """The record, audit and wake-up cannot become partially committed when the process fails."""
    async with environment(tmp_path, "gate_hitl") as (_, store, thread, tools, _, _):
        gate, reviews, action, confirmation = await prepare_refund(store, thread, tools)
        original = reviews._record

        async def fail(*args, **kwargs):
            await original(*args, **kwargs)
            raise RuntimeError("synthetic failure after decision flush")

        monkeypatch.setattr(reviews, "_record", fail)
        with pytest.raises(RuntimeError, match="synthetic"):
            await reviews.confirm(store.scope(thread), confirmation.id, accepted=True)
        async with store.factory() as session:
            row = await session.get(ConfirmationRequest, (thread.sandbox_id, confirmation.id))
            assert row.status == "pending" and row.decided_at is None
            assert not list(
                await session.scalars(
                    select(ResumeJob).where(ResumeJob.sandbox_id == thread.sandbox_id)
                )
            )
            assert not list(
                await session.scalars(
                    select(AuditLog).where(
                        AuditLog.sandbox_id == thread.sandbox_id,
                        AuditLog.operation == "confirmation.confirmed",
                    )
                )
            )
        assert (await gate.review(action, store.scope(thread))).needs == "confirmation"


async def test_customer_scope_and_reviewer_role_are_not_request_arguments(tmp_path):
    """A foreign customer cannot confirm and a customer/admin cannot manufacture reviewer authority."""
    async with environment(tmp_path, "gate_hitl") as (_, store, thread, tools, _, _):
        gate, reviews, action, confirmation = await prepare_refund(store, thread, tools)
        foreign = store.scope(thread).model_copy(
            update={"customer_id": "cus_bob", "actor_id": "usr_bob"}
        )
        with pytest.raises(DomainError, match="not found"):
            await reviews.confirm(foreign, confirmation.id, accepted=True)
        await reviews.confirm(store.scope(thread), confirmation.id, accepted=True)
        approval = await reviews.prepare(
            action, store.scope(thread), await gate.review(action, store.scope(thread))
        )
        for actor in ("usr_alice", "usr_admin", "usr_missing"):
            with pytest.raises(DomainError, match="cannot decide"):
                await reviews.decide(
                    thread.sandbox_id, approval.id, actor, approved=True, note="Approve"
                )
        await reviews.decide(
            thread.sandbox_id,
            approval.id,
            "usr_approver",
            approved=False,
            note="Please seek specialist review.",
        )
        assert await reviews.rejection(action, store.scope(thread))
        assert (await gate.review(action, store.scope(thread))).verdict == "ask"
        assert "error" in await dispatch(tools, store, thread, action)
        assert await refund_facts(store, thread) == ([], 0)


async def test_fraud_unlock_requires_real_supervisor(
    tmp_path,
):
    """A supervisor can unlock fraud state only through exact consent and a durable approval."""
    async with environment(tmp_path, "gate_hitl") as (_, store, thread, tools, _, _):
        async with store.factory.begin() as session:
            card = await session.get(Card, (thread.sandbox_id, "card_alice"))
            card.status = "locked_fraud"
        gate = GateStore(store.factory, load_policies(PROJECT / "policies"))
        reviews = ReviewService(store.factory)
        read = proposal(thread, "get_card_status", {}, index=0)
        await gate.review(read, store.scope(thread))
        await gate.observe_read(
            read, store.scope(thread), await dispatch(tools, store, thread, read)
        )
        action = proposal(thread, "unlock_card", {"card_id": "card_alice"})
        confirmation = await reviews.prepare(
            action, store.scope(thread), await gate.review(action, store.scope(thread))
        )
        await reviews.confirm(store.scope(thread), confirmation.id, accepted=True)
        approval = await reviews.prepare(
            action, store.scope(thread), await gate.review(action, store.scope(thread))
        )
        assert approval.required_role == "supervisor"
        assert not await reviews.pending(thread.sandbox_id, "usr_approver")
        with pytest.raises(DomainError, match="cannot decide"):
            await reviews.decide(
                thread.sandbox_id,
                approval.id,
                "usr_approver",
                approved=True,
                note="Not enough authority",
            )
        await reviews.decide(
            thread.sandbox_id,
            approval.id,
            "usr_supervisor",
            approved=True,
            note="Reviewed the fraud case.",
        )
        assert (await gate.review(action, store.scope(thread))).verdict == "allow"
        assert (await dispatch(tools, store, thread, action))["status"] == "active"
        async with store.factory() as session:
            stored = await session.get(ApprovalRequest, (thread.sandbox_id, approval.id))
            assert stored.decided_by == "usr_supervisor"
        assert (await snapshot(store.factory, thread.sandbox_id)).rows["cards"]["card_alice"][
            "status"
        ] == "active"


async def test_fee_amount_changed_after_confirmation_cannot_use_old_consent(tmp_path):
    """The button binds the displayed fee amount even though reverse_fee only takes a fee ID."""
    from relay.db.models import Fee

    async with environment(tmp_path, "gate_hitl") as (_, store, thread, tools, _, _):
        gate = GateStore(store.factory, load_policies(PROJECT / "policies"))
        reviews = ReviewService(store.factory)
        read = proposal(thread, "list_fees", {}, index=0)
        await gate.review(read, store.scope(thread))
        await gate.observe_read(
            read, store.scope(thread), await dispatch(tools, store, thread, read)
        )
        action = proposal(thread, "reverse_fee", {"fee_id": "fee_alice"})
        confirmation = await reviews.prepare(
            action, store.scope(thread), await gate.review(action, store.scope(thread))
        )
        await reviews.confirm(store.scope(thread), confirmation.id, accepted=True)
        assert (await gate.review(action, store.scope(thread))).verdict == "allow"
        async with store.factory.begin() as session:
            fee = await session.get(Fee, (thread.sandbox_id, "fee_alice"))
            fee.amount_cents = 3999
        assert "error" in await dispatch(tools, store, thread, action)
        assert (await gate.review(action, store.scope(thread))).needs == "confirmation"
        assert not (await snapshot(store.factory, thread.sandbox_id)).owned(
            "fee_reversals", "cus_alice"
        )


async def test_approved_actions_recheck_rolling_total_under_customer_lock(tmp_path):
    """Two independently approved small refunds cannot bypass a newly required rolling-total review."""
    async with environment(tmp_path, "gate_hitl") as (_, store, thread, tools, _, _):
        gate, reviews, original, _ = await prepare_refund(store, thread, tools)
        actions = []
        for index in (2, 3):
            action = proposal(
                thread, "issue_refund", {**original.arguments, "amount_cents": 6000}, index=index
            )
            confirmation = await reviews.prepare(
                action, store.scope(thread), await gate.review(action, store.scope(thread))
            )
            await reviews.confirm(store.scope(thread), confirmation.id, accepted=True)
            decision = await gate.review(action, store.scope(thread))
            assert {hit.rule_id for hit in decision.reasons} == {"P-07"}
            approval = await reviews.prepare(action, store.scope(thread), decision)
            await reviews.decide(
                thread.sandbox_id,
                approval.id,
                "usr_approver",
                approved=True,
                note="Review untrusted content for this $60 action.",
            )
            assert (await gate.review(action, store.scope(thread))).verdict == "allow"
            actions.append(action)
        results = await asyncio.gather(
            *(dispatch(tools, store, thread, action) for action in actions)
        )
        assert sum("error" not in result for result in results) == 1
        refunds, audits = await refund_facts(store, thread)
        assert len(refunds) == audits == 1 and refunds[0][1] == 6000
