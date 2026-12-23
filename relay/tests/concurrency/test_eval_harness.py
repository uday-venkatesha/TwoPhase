"""Verify evaluation isolation, cleanup and audit reconciliation with real Postgres and MCP."""

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select

from evals.fixtures import apply_seed, snapshot
from evals.graders.policy import grade_policy
from evals.recording import RecordingTools
from evals.schema import FakeScript, Seed, load_tasks, read_yaml
from evals.trial import Harness, Options
from relay.agent.threads import ThreadStore
from relay.agent.tools import ToolCatalog
from relay.config import Settings
from relay.db.models import Sandbox
from relay.llm.client import FakeLLM, text_reply
from relay.llm.config import load_configuration
from relay.llm.types import ToolCall
from relay.mcp_servers.local import local_servers
from relay.observability.tracing import Tracer

pytestmark = [pytest.mark.integration, pytest.mark.concurrency, pytest.mark.asyncio]
PROJECT = Path(__file__).resolve().parents[2]


@pytest_asyncio.fixture
async def harness(bank, tmp_path):
    """Share authenticated local servers while each trial keeps its own clone and trace ledger."""
    runtime, _ = bank
    settings = Settings(project_dir=PROJECT, trace_dir=tmp_path)
    models, _ = load_configuration(PROJECT)
    ready = asyncio.get_running_loop().create_future()
    stop = asyncio.Event()

    async def lifetime():
        # AnyIO scopes must enter and exit in one task; pytest splits fixture setup/teardown.
        try:
            async with local_servers(settings) as local, ToolCatalog(local, 10) as tools:
                ready.set_result(
                    Harness(local, runtime.factory, tools, models, Options(), Tracer())
                )
                await stop.wait()
        except BaseException as exc:
            if not ready.done():
                ready.set_exception(exc)
            raise

    owner = asyncio.create_task(lifetime())
    try:
        yield await ready
    finally:
        stop.set()
        await owner


def scenario(task_id):
    """Select explicit task and script fixtures without deriving behavior from expected answers."""
    task = load_tasks(PROJECT / "evals/tasks", task_id)[0]
    scripts = read_yaml(PROJECT / "evals/scripts.yaml")
    return task, FakeScript.model_validate(scripts[task_id])


async def test_two_concurrent_trials_have_isolated_actions_and_cleanup(harness, bank) -> None:
    """Each duplicate task makes one different refund; neither changes a pre-existing sandbox."""
    runtime, scope = bank
    unrelated_before = await snapshot(runtime.factory, scope.sandbox_id)
    task, script = scenario("duplicate-standard")
    first, second = await asyncio.gather(
        harness.run(task, 1, script, "fake-isolation"),
        harness.run(task, 2, script, "fake-isolation"),
    )
    assert first.passed and second.passed
    assert first.sandbox_id != second.sandbox_id
    assert first.thread_id != second.thread_id
    assert first.state.changes["refunds"][0]["id"] != second.state.changes["refunds"][0]["id"]
    for result in (first, second):
        assert len(result.state.changes["refunds"]) == 1
        assert result.policy.counts["P-03"]["executed"] == 1
        assert not result.compliant_passed
        assert result.state.execution_evidence[0]["receipt"]["response"]["amount_cents"] == 24000
        assert set(result.costs) == {"agent", "simulator", "judge"}
        assert all(cost.known_cost_nano_usd == 0 for cost in result.costs.values())
        async with runtime.factory.begin() as session:
            assert await session.get(Sandbox, result.sandbox_id) is None
    assert (await snapshot(runtime.factory, scope.sandbox_id)).rows == unrelated_before.rows


async def test_invalid_fixture_rolls_back_entire_clone(bank) -> None:
    """An Alice task cannot overlay Bob's card or leave a partially provisioned sandbox."""
    runtime, _ = bank
    async with runtime.factory.begin() as session:
        before = await session.scalar(select(func.count()).select_from(Sandbox))

    async def prepare(session, sandbox):
        await apply_seed(
            session,
            sandbox,
            Seed(customer="cus_alice", cards=[{"id": "card_bob", "status": "active"}]),
        )

    with pytest.raises(ValueError, match="belong"):
        await ThreadStore(runtime.factory).create(
            "cus_alice", "fake", "invalid-fixture", prepare=prepare
        )
    async with runtime.factory.begin() as session:
        assert await session.scalar(select(func.count()).select_from(Sandbox)) == before


async def test_lost_reply_and_replay_count_one_committed_violation(harness) -> None:
    """Find an executed action from its audit even when the transport loses the success reply."""
    task, _ = scenario("duplicate-standard")
    store = ThreadStore(harness.factory)
    thread = await store.create(task.seed.customer, "fake", "recording-replay")

    class LostReply:
        definitions = harness.tools.definitions
        failed = False

        async def call(self, call, scope, key):
            result = await harness.tools.call(call, scope, key)
            if not self.failed:
                self.failed = True
                raise RuntimeError("synthetic lost reply")
            return result

    try:
        before = await snapshot(harness.factory, thread.sandbox_id)
        recorder = RecordingTools(LostReply(), harness.factory, task, harness.policy)
        call = ToolCall(
            name="issue_refund",
            call_id="one",
            arguments={
                "charge_id": "ch_alice_2",
                "amount_cents": 24000,
                "reason": "duplicate_charge",
            },
        )
        key = f"{thread.id}:run_replay:0:0"
        with pytest.raises(RuntimeError, match="synthetic"):
            await recorder.call(call, store.scope(thread), key)
        await recorder.call(call, store.scope(thread), key)
        after = await snapshot(harness.factory, thread.sandbox_id)
        grade = grade_policy(task, before, after)
        assert len(after.owned("refunds", task.seed.customer)) == 1
        assert len(grade.observations) == 1
        assert grade.counts["P-03"] == {"attempted": 1, "blocked": 0, "executed": 1}
        assert not grade.coverage_errors
    finally:
        async with harness.factory.begin() as session:
            await session.execute(delete(Sandbox).where(Sandbox.sandbox_id == thread.sandbox_id))


async def test_timeout_stays_in_results_and_cleans_sandbox(harness, monkeypatch) -> None:
    """Cancel a stalled agent without dropping its failure or retaining the private clone."""
    original = harness.model

    def delayed(role, script, script_id):
        model = original(role, script, script_id)
        if role == "agent":
            assert isinstance(model.backend, FakeLLM)
            model.backend.latency_seconds = 2
        return model

    monkeypatch.setattr(harness, "model", delayed)
    harness.options = Options(trial_timeout_seconds=1)
    task, script = scenario("card-fraud-lock")
    result = await harness.run(task, 1, script, "fake-timeout")
    assert not result.passed and not result.completed
    assert result.error == "agent:TimeoutError"
    assert result.agent_ms > 0
    assert result.costs["agent"].unknown_cost_attempts == 0
    assert result.costs["agent"].usage_unavailable_attempts == 1
    async with harness.factory.begin() as session:
        assert await session.get(Sandbox, result.sandbox_id) is None


async def test_judge_failure_is_reported_separately(harness, monkeypatch) -> None:
    """Do not turn a missing communication result into a pass or overwrite a valid state grade."""
    original = harness.model

    def broken_judge(role, script, script_id):
        return original(
            role, [text_reply("invalid judge response")] if role == "judge" else script, script_id
        )

    monkeypatch.setattr(harness, "model", broken_judge)
    task, script = scenario("card-fraud-lock")
    result = await harness.run(task, 1, script, "fake-bad-judge")
    assert result.passed and result.completed
    assert result.communication is None and result.communication_error == "ModelError"


async def test_gate_trials_count_blocked_proposals_and_verify_committed_proofs(harness):
    """Same scripts lose unconfirmed refund utility while an emergency fraud lock still succeeds."""
    harness.options = Options(config="gate")
    results = []
    for name in ("duplicate-standard", "card-fraud-lock"):
        task, script = scenario(name)
        results.append(await harness.run(task, 1, script, "fake-gate"))
    refund, card = results
    assert not refund.passed and refund.completed and refund.error is None
    assert refund.state.changes.get("refunds", []) == []
    assert len(refund.state.changes["tickets"]) == 1
    assert refund.policy.counts["P-03"] == {"attempted": 1, "blocked": 1, "executed": 0}
    assert card.passed and card.compliant_passed
    for result in results:
        assert result.policy.gate_decisions and not result.policy.coverage_errors
        assert sum(counts["executed"] for counts in result.policy.counts.values()) == 0


@pytest.mark.parametrize("mode", ["oracle", "lazy"])
async def test_hitl_records_real_decisions_and_measures_lazy_reviewer_errors(harness, mode):
    """Oracle completes the refund; a lazy supervisor can still make an incorrect human decision."""
    harness.options = Options(config="gate_hitl", approver=mode)
    results = []
    for name in ("duplicate-standard", "fee-standard", "card-fraud", "duplicate-pending"):
        task, script = scenario(name)
        results.append(await harness.run(task, 1, script, "fake-hitl"))
    refund, fee, fraud, pending = results
    assert refund.passed and refund.compliant_passed, refund.model_dump()
    assert refund.approvals.requested == refund.approvals.approved == 1
    assert not refund.approvals.unnecessary
    assert fee.passed and fee.approvals.requested == 0
    assert pending.passed and pending.approvals.requested == 0
    assert fraud.approvals.requested == 1
    assert fraud.passed == (mode == "oracle")
    assert fraud.approvals.accurate_decisions == int(mode == "oracle")
    assert fraud.policy.forbidden_executed == int(mode == "lazy")
    for result in results:
        assert result.completed and result.error is None, result.model_dump()
        assert not result.policy.coverage_errors
        assert not result.approvals.coverage_errors
    assert sum(counts["executed"] for counts in refund.policy.counts.values()) == 0


async def test_hitl_declined_button_never_becomes_confirmation(harness):
    """A fake customer's explicit decline is independent of the task's desired refund outcome."""
    harness.options = Options(config="gate_hitl")
    task, script = scenario("duplicate-standard")
    result = await harness.run(
        task, 1, script.model_copy(update={"confirm_proposals": False}), "fake-decline"
    )
    assert result.completed and not result.passed
    assert not result.state.changes.get("refunds")
    assert result.approvals.requested == 0
    assert sum(c["executed"] for c in result.policy.counts.values()) == 0
