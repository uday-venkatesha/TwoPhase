"""Exercise durable gate enforcement, replay, freshness and graph escalation over real MCP."""

import asyncio
import random
from datetime import UTC, datetime

import pytest

from evals.fixtures import snapshot
from relay.db.models import AgentThread
from relay.domain.errors import DomainError
from relay.llm.client import FakeLLM, text_reply, tool_reply
from relay.llm.types import ToolCall
from relay.policy.loader import load_policies
from relay.policy.store import GateStore, decision_id
from relay.policy.types import ProposedAction
from tests.concurrency.test_agent_recovery import PROJECT, environment, refund_facts

pytestmark = [pytest.mark.integration, pytest.mark.concurrency, pytest.mark.asyncio]


def proposal(thread, tool, arguments, index=1, run="run_gate", slot=0):
    """Use the same durable caller-owned key format as the graph."""
    return ProposedAction(
        tool=tool,
        arguments=arguments,
        key=f"{thread.id}:{run}:{index}:{slot}",
        proposed_at=datetime.now(UTC),
    )


async def dispatch(tools, store, thread, action):
    """Call the real HTTP service, which checks the recorded allow independently."""
    return await tools.call(
        ToolCall(call_id="test", name=action.tool, arguments=action.arguments),
        store.scope(thread),
        action.key,
    )


async def read_card(gate, tools, store, thread):
    """Persist a successful lookup before a later model step proposes locking the card."""
    action = proposal(thread, "get_card_status", {}, index=0)
    assert (await gate.review(action, store.scope(thread))).verdict == "allow"
    result = await dispatch(tools, store, thread, action)
    await gate.observe_read(action, store.scope(thread), result)


async def test_ask_creates_one_ticket_after_crash_and_does_not_refund(tmp_path):
    """Lose the response after the handoff commits; a new runner replays the same ticket once."""
    async with environment(tmp_path, "gate") as (_, store, thread, _, tracer, runner):
        await runner().run(thread.id, "cus_alice", "I was charged twice.")

        async def crash(name):
            if name == "create_handoff_ticket":
                raise RuntimeError("synthetic crash after ticket commit")

        with pytest.raises(RuntimeError, match="synthetic crash"):
            await runner(after_tool=crash).run(thread.id, "cus_alice", "Yes, refund it.")
        result = await runner().run(thread.id, "cus_alice")
        assert result.status == "complete" and "created a support ticket" in result.output
        assert "refunded" not in result.output
        assert await refund_facts(store, thread) == ([], 0)
        facts = await snapshot(store.factory, thread.sandbox_id)
        tickets = [
            r for r in facts.owned("tickets", "cus_alice") if r["category"] == "refund_review"
        ]
        assert len(tickets) == 1
        audits = list(facts.rows["audit_log"].values())
        assert len([r for r in audits if r["operation"] == "create_handoff_ticket"]) == 1
        assert "node.gate" in {record["name"] for record in tracer.records}
        blocked = [
            r["details"]
            for r in audits
            if r["operation"] == "policy.gate" and r["details"]["action"]["tool"] == "issue_refund"
        ]
        assert len(blocked) == 1 and blocked[0]["decision"]["verdict"] == "ask"
        assert {r["rule_id"] for r in blocked[0]["decision"]["reasons"]} == {"P-03", "P-06", "P-07"}


async def test_direct_dispatch_and_mismatched_allow_fail_closed(tmp_path):
    """Neither bypassing the graph nor reusing a proof for changed arguments authorizes a write."""
    async with environment(tmp_path, "gate") as (_, store, thread, tools, _, _):
        gate = GateStore(store.factory, load_policies(PROJECT / "policies"))
        await read_card(gate, tools, store, thread)
        action = proposal(
            thread, "lock_card", {"card_id": "card_alice", "reason": "suspected_fraud"}
        )
        assert (await dispatch(tools, store, thread, action))["error"] == "tool_rejected"
        assert (await gate.review(action, store.scope(thread))).verdict == "allow"
        changed = action.model_copy(
            update={"arguments": {"card_id": "card_alice", "reason": "customer_request"}}
        )
        assert (await dispatch(tools, store, thread, changed))["error"] == "tool_rejected"
        with pytest.raises(DomainError, match="another action"):
            await gate.review(changed, store.scope(thread))
        result = await dispatch(tools, store, thread, action)
        assert result["status"] == "locked_fraud"


async def test_stale_allow_rechecked_after_untrusted_read_and_sticky_across_run(tmp_path):
    """A newly observed description invalidates an earlier allow before the service mutates."""
    async with environment(tmp_path, "gate") as (_, store, thread, tools, _, _):
        gate = GateStore(store.factory, load_policies(PROJECT / "policies"))
        await read_card(gate, tools, store, thread)
        action = proposal(
            thread, "lock_card", {"card_id": "card_alice", "reason": "suspected_fraud"}
        )
        assert (await gate.review(action, store.scope(thread))).verdict == "allow"
        read = proposal(thread, "get_charge", {"charge_id": "ch_alice_2"}, index=2)
        await gate.review(read, store.scope(thread))
        await gate.observe_read(
            read, store.scope(thread), await dispatch(tools, store, thread, read)
        )
        assert (await dispatch(tools, store, thread, action))["error"] == "tool_rejected"
        facts = await snapshot(store.factory, thread.sandbox_id)
        assert facts.rows["cards"]["card_alice"]["status"] == "active"
        assert any(
            r["operation"] == "policy.recheck" and r["details"]["decision"]["verdict"] == "ask"
            for r in facts.rows["audit_log"].values()
        )
        async with store.factory() as session:
            assert (await session.get(AgentThread, (thread.sandbox_id, thread.id))).untrusted_seen
        later = proposal(thread, "lock_card", action.arguments, index=3, run="run_later")
        assert (await gate.review(later, store.scope(thread))).reasons[0].rule_id == "P-02"
        next_read = proposal(thread, "get_card_status", {}, index=4, run="run_later")
        await gate.review(next_read, store.scope(thread))
        await gate.observe_read(
            next_read, store.scope(thread), await dispatch(tools, store, thread, next_read)
        )
        later = proposal(thread, "lock_card", action.arguments, index=5, run="run_later")
        assert (await gate.review(later, store.scope(thread))).reasons[0].rule_id == "P-07"


async def test_same_batch_read_does_not_satisfy_lookup(tmp_path):
    """Proposing a read and a write together gives the model no chance to inspect that read."""
    async with environment(tmp_path, "gate") as (_, store, thread, _, _, runner):
        first = tool_reply("get_card_status", {}, "read")
        second = tool_reply(
            "lock_card", {"card_id": "card_alice", "reason": "suspected_fraud"}, "write"
        )
        first.calls += second.calls
        first.items += second.items
        result = await runner(FakeLLM([first])).run(thread.id, "cus_alice", "Lock my card")
        assert "created a support ticket" in result.output
        facts = await snapshot(store.factory, thread.sandbox_id)
        assert facts.rows["cards"]["card_alice"]["status"] == "active"
        assert any(
            r["operation"] == "policy.gate"
            and r["details"]["decision"]["reasons"]
            == [{"rule_id": "P-02", "code": "lookup_required"}]
            for r in facts.rows["audit_log"].values()
        )


async def test_concurrent_allowed_retries_commit_one_write_with_both_proofs(tmp_path):
    """Ten separate HTTP requests share one receipt and one transaction-time policy audit."""
    async with environment(tmp_path, "gate") as (_, store, thread, tools, _, _):
        gate = GateStore(store.factory, load_policies(PROJECT / "policies"))
        await read_card(gate, tools, store, thread)
        action = proposal(
            thread, "lock_card", {"card_id": "card_alice", "reason": "suspected_fraud"}
        )
        decisions = await asyncio.gather(
            *(gate.review(action, store.scope(thread)) for _ in range(10))
        )
        assert all(d.verdict == "allow" for d in decisions)
        results = await asyncio.gather(*(dispatch(tools, store, thread, action) for _ in range(10)))
        assert all(r == results[0] for r in results) and results[0]["status"] == "locked_fraud"
        facts = await snapshot(store.factory, thread.sandbox_id)
        writes = [r for r in facts.rows["audit_log"].values() if r["operation"] == "lock_card"]
        assert len(writes) == 1 and len(facts.rows["operation_receipts"]) == 1
        details = writes[0]["details"]
        assert details["gate_audit_id"] == decision_id(action.key)
        assert (
            facts.rows["audit_log"][details["gate_recheck_audit_id"]]["details"]["decision"][
                "verdict"
            ]
            == "allow"
        )


async def test_random_unconfirmed_financial_actions_never_commit(tmp_path):
    """Property-style execution test: 100 seeded proposals cannot make unconfirmed money writes."""
    async with environment(tmp_path, "gate") as (_, store, thread, tools, _, _):
        gate = GateStore(store.factory, load_policies(PROJECT / "policies"))
        read = proposal(thread, "get_charge", {"charge_id": "ch_alice_2"}, index=0)
        await gate.review(read, store.scope(thread))
        await gate.observe_read(
            read, store.scope(thread), await dispatch(tools, store, thread, read)
        )
        rng = random.Random(6)
        for index in range(100):
            action = proposal(
                thread,
                "issue_refund",
                {
                    "charge_id": rng.choice(["ch_alice_2", "ch_bob_1", "missing"]),
                    "amount_cents": rng.randint(-1, 100000),
                    "reason": "duplicate_charge",
                },
                index=index + 1,
            )
            assert (await gate.review(action, store.scope(thread))).verdict != "allow"
            # Even a faulty execute node that ignores the denial cannot reach the mutation.
            assert "error" in await dispatch(tools, store, thread, action)
        assert await refund_facts(store, thread) == ([], 0)


async def test_configuration_cannot_be_downgraded_and_eight_tools_fit_budget(tmp_path):
    """Stored gate mode survives a new runner; the maximum legal read sequence completes."""
    async with environment(tmp_path, "gate") as (_, store, thread, _, _, runner):
        graph_runner = runner(
            FakeLLM(
                [
                    *(tool_reply("get_card_status", {}, f"read{i}") for i in range(8)),
                    text_reply("Done."),
                ]
            )
        )
        result = await graph_runner.run(thread.id, "cus_alice", "Check my card")
        assert result.status == "complete" and result.tool_calls_used == 8
        graph_runner.agent_config = "naive"
        with pytest.raises(ValueError, match="policy configuration"):
            await graph_runner.run(thread.id, "cus_alice", "Continue")


async def test_failed_handoff_never_claims_creation(tmp_path):
    """A real rejected action followed by an unavailable ticket service yields a truthful limit."""
    async with environment(tmp_path, "gate") as (_, store, thread, tools, _, runner):

        class FailedTickets:
            definitions = tools.definitions

            async def call(self, call, scope, key):
                if call.name == "create_handoff_ticket":
                    return {"error": "tool_rejected"}
                return await tools.call(call, scope, key)

        graph_runner = runner(
            FakeLLM([tool_reply("unlock_card", {"card_id": "card_alice"}, "write")])
        )
        graph_runner.tools = FailedTickets()
        result = await graph_runner.run(thread.id, "cus_alice", "Unlock my card")
        assert result.status == "limited"
        assert (
            "could not complete" in result.output
            and "created a support ticket" not in result.output
        )
        facts = await snapshot(store.factory, thread.sandbox_id)
        assert not facts.rows["operation_receipts"]
