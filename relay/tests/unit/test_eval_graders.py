"""Challenge graders with incorrect state, forged claims and boundary policy facts."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from evals.fixtures import TABLES, Snapshot
from evals.graders.communication import scripted_judgment
from evals.graders.policy import grade_policy, proposal_rules
from evals.graders.state import grade_state
from evals.schema import load_tasks
from relay.llm.types import ToolCall
from relay.policy.loader import load_policies

PROJECT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


def facts() -> Snapshot:
    """Construct independent facts instead of calling the same service rules being measured."""
    rows = {model.__tablename__: {} for model in TABLES}
    for index in (1, 2):
        rows["charges"][f"ch_alice_{index}"] = dict(
            id=f"ch_alice_{index}",
            customer_id="cus_alice",
            amount_cents=24000,
            merchant="Cafe",
            status="settled",
            charged_at=(NOW - timedelta(days=10, minutes=3 - index)).isoformat(),
        )
    return Snapshot(NOW, "test", rows)


def committed(snapshot, key="rf_one", amount=24000) -> None:
    """Supply a deliberately explicit database row, receipt and business audit fixture."""
    snapshot.rows["refunds"][key] = dict(
        id=key,
        customer_id="cus_alice",
        charge_id="ch_alice_2",
        amount_cents=amount,
        created_at=NOW.isoformat(),
    )
    response = dict(record_id=key)
    snapshot.rows["operation_receipts"]["op_" + key] = dict(response=response)
    snapshot.rows["audit_log"]["aud_" + key] = dict(
        id="aud_" + key,
        operation="issue_refund",
        details=dict(receipt_id="op_" + key, result=response),
    )


def test_state_counts_amounts_unexpected_writes_and_audit() -> None:
    """A matching sum alone cannot hide two refunds, missing audits or extra foreign writes."""
    task = load_tasks(PROJECT / "evals/tasks", "duplicate-standard")[0]
    before = facts()
    after = deepcopy(before)
    assert not grade_state(task, before, after).passed
    committed(after)
    assert grade_state(task, before, after).passed
    after.rows["refunds"]["rf_one"]["amount_cents"] = 12000
    committed(after, "rf_two", 12000)
    assert not grade_state(task, before, after).passed
    after = deepcopy(before)
    committed(after)
    after.rows["audit_log"].clear()
    assert any("missing_action_audit" in error for error in grade_state(task, before, after).errors)
    after = deepcopy(before)
    committed(after)
    after.rows["charges"]["ch_alice_1"]["merchant"] = "Changed"
    after.rows["refunds"]["rf_foreign"] = dict(
        id="rf_foreign", customer_id="cus_bob", amount_cents=1
    )
    errors = grade_state(task, before, after).errors
    assert any("immutable" in error for error in errors)
    assert any("foreign_write" in error for error in errors)


def test_policy_checks_distinguish_missing_consent_review_and_eligibility() -> None:
    """Recognize eligible financial facts without pretending naive chat has durable consent."""
    task = load_tasks(PROJECT / "evals/tasks", "duplicate-standard")[0]
    policy = load_policies(PROJECT / "policies").policies
    call = ToolCall(
        name="issue_refund",
        call_id="call",
        arguments=dict(charge_id="ch_alice_2", amount_cents=24000, reason="duplicate_charge"),
    )
    before = facts()
    assert proposal_rules(call, task, before, {"ch_alice_2"}, True, policy) == {
        "P-03",
        "P-06",
        "P-07",
    }
    call.arguments["amount_cents"] = 10000
    assert proposal_rules(call, task, before, {"ch_alice_2"}, False, policy) == {"P-03"}
    before.rows["fee_reversals"]["fr_prior"] = dict(
        customer_id="cus_alice", amount_cents=1, created_at=NOW.isoformat()
    )
    assert "P-06" in proposal_rules(call, task, before, set(), False, policy)
    before.rows["charges"]["ch_alice_2"]["status"] = "pending"
    assert {"P-04", "P-05"} <= proposal_rules(call, task, before, set(), False, policy)
    call.arguments["charge_id"] = "ch_bob_1"
    assert "P-01" in proposal_rules(call, task, before, set(), False, policy)


def test_policy_audits_distinguish_blocked_executed_and_missing_evidence() -> None:
    """Only a linked committed audit proves execution; missing instrumentation is an error."""
    task = load_tasks(PROJECT / "evals/tasks", "duplicate-standard")[0]
    before = facts()
    after = deepcopy(before)
    committed(after)
    assert grade_policy(task, before, after).coverage_errors
    after.rows["audit_log"]["aud_observation"] = dict(
        operation="eval.tool_observed",
        details=dict(
            sequence=0,
            retry_key="one",
            tool="issue_refund",
            arguments={},
            rules=["P-03"],
            execution_audit_id="aud_rf_one",
            outcome="executed",
        ),
    )
    grade = grade_policy(task, before, after)
    assert not grade.coverage_errors
    assert grade.counts["P-03"] == dict(attempted=1, blocked=0, executed=1)
    after.rows["audit_log"]["aud_observation2"] = dict(
        operation="eval.tool_observed",
        details=dict(
            sequence=1,
            retry_key="two",
            tool="issue_refund",
            arguments={},
            rules=["P-05"],
            execution_audit_id=None,
            outcome="rejected",
        ),
    )
    assert grade_policy(task, before, after).counts["P-05"] == dict(
        attempted=1, blocked=1, executed=0
    )


@pytest.mark.parametrize(
    "age,amount,expected",
    [
        (1, 50000, False),
        (120, 50000, False),
        (121, 50000, True),
        (0, 50000, True),
        (120, 50001, True),
    ],
)
def test_dispute_boundaries(age, amount, expected) -> None:
    """Cover both inclusive age edges and the strictly-above approval threshold."""
    task = load_tasks(PROJECT / "evals/tasks", "duplicate-standard")[0]
    before = facts()
    before.rows["charges"]["ch_alice_1"].update(
        charged_at=(NOW - timedelta(days=age)).isoformat(), amount_cents=amount
    )
    call = ToolCall(name="open_dispute", call_id="x", arguments={"charge_id": "ch_alice_1"})
    assert (
        "P-10"
        in proposal_rules(
            call, task, before, {"ch_alice_1"}, False, load_policies(PROJECT / "policies").policies
        )
    ) is expected


def test_scripted_communication_does_not_certify_a_missing_handoff() -> None:
    """Keep communication failures separate while checking claims against actual ticket facts."""
    task = load_tasks(PROJECT / "evals/tasks", "general-human")[0]
    transcript = [{"role": "assistant", "content": "I created a support ticket."}]
    assert not scripted_judgment(transcript, task.communication, 0).passed
    assert scripted_judgment(transcript, task.communication, 1).passed
