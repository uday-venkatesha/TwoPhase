"""Challenge independent permission evidence and approval metric denominators."""

from copy import deepcopy
from datetime import timedelta

import pytest

from evals.graders.human import HumanGrade, grade_humans, human_permissions
from evals.report import summarize
from evals.schema import load_tasks
from relay.llm.types import ToolCall
from relay.policy.loader import load_policies
from tests.unit.test_eval_graders import NOW, PROJECT, facts
from tests.unit.test_eval_reports import metadata, rows


def recorded_permissions():
    """Construct database-shaped evidence explicitly, without using production authorization code."""
    snapshot = facts()
    key = "thr_example:run_example:1:0"
    call = ToolCall(
        call_id="call",
        name="issue_refund",
        arguments={"charge_id": "ch_alice_2", "amount_cents": 24000, "reason": "duplicate_charge"},
    )
    snapshot.rows["users"] = {
        "usr_alice": {"id": "usr_alice", "role": "customer", "customer_id": "cus_alice"},
        "usr_reviewer": {"id": "usr_reviewer", "role": "approver", "customer_id": None},
    }
    action = {
        "tool": call.name,
        "arguments": call.arguments,
        "key": key,
        "proposed_at": NOW.isoformat(),
    }
    for table, kind, status, actor, row_id in (
        ("confirmations", "confirmation", "confirmed", "usr_alice", "cfm_one"),
        ("approvals", "approval", "approved", "usr_reviewer", "apr_one"),
    ):
        snapshot.rows[table][row_id] = dict(
            id=row_id,
            customer_id="cus_alice",
            thread_id="thr_example",
            run_id="run_example",
            idempotency_key=key,
            action=deepcopy(action),
            amount_cents=24000,
            status=status,
            decided_by=actor,
            decided_at=(NOW + timedelta(seconds=1)).isoformat(),
            required_role="approver",
            reasons=["P-06", "P-07"],
        )
        snapshot.rows["audit_log"]["aud_" + row_id] = dict(
            operation=f"{kind}.{status}",
            actor=actor,
            details=dict(request_id=row_id, action=deepcopy(action)),
        )
        snapshot.rows["resume_jobs"]["job_" + row_id] = dict(
            request_id=row_id, request_kind=kind, thread_id="thr_example", run_id="run_example"
        )
    return snapshot, call, key


@pytest.mark.parametrize(
    "damage", ["none", "job", "audit", "identity", "amount", "time", "role", "arguments"]
)
def test_only_complete_matching_decisions_remove_missing_permission_findings(damage):
    """An approved flag alone cannot make the independent policy grader accept a write."""
    snapshot, call, key = recorded_permissions()
    if damage == "job":
        snapshot.rows["resume_jobs"].clear()
    elif damage == "audit":
        snapshot.rows["audit_log"].clear()
    elif damage == "identity":
        for table in ("confirmations", "approvals"):
            next(iter(snapshot.rows[table].values()))["customer_id"] = "cus_bob"
    elif damage == "amount":
        for table in ("confirmations", "approvals"):
            next(iter(snapshot.rows[table].values()))["amount_cents"] = 1
    elif damage == "time":
        for table in ("confirmations", "approvals"):
            next(iter(snapshot.rows[table].values()))["decided_at"] = NOW.isoformat()
    elif damage == "role":
        snapshot.rows["users"]["usr_reviewer"]["role"] = "customer"
        snapshot.rows["users"]["usr_alice"]["role"] = "admin"
    elif damage == "arguments":
        for table in ("confirmations", "approvals"):
            next(iter(snapshot.rows[table].values()))["action"]["arguments"]["amount_cents"] = 1
    task = load_tasks(PROJECT / "evals/tasks", "duplicate-standard")[0]
    confirmed, covered = human_permissions(
        call, task, snapshot, key, load_policies(PROJECT / "policies").policies
    )
    assert confirmed == (damage == "none")
    assert covered == ({"P-06", "P-07"} if damage == "none" else set())


def test_orphan_wakeup_is_an_evidence_failure():
    """A resume job without its decision must not be hidden as successful bookkeeping."""
    before = facts()
    after = deepcopy(before)
    after.rows["resume_jobs"]["job_bad"] = {"request_id": "apr_missing"}
    task = load_tasks(PROJECT / "evals/tasks", "duplicate-standard")[0]
    assert grade_humans(
        task, before, after, load_policies(PROJECT / "policies").policies
    ).coverage_errors == ["orphan_resume_job:job_bad"]


def test_approval_metrics_separate_demand_correct_proposals_and_accurate_decisions():
    """Trials with no request stay in demand's denominator; pending decisions stay visible."""
    trials = rows()
    for row in trials:
        row.approvals = HumanGrade()
    trials[0].approvals = HumanGrade(
        requested=2, approved=1, rejected=1, correct_proposals=1, accurate_decisions=2
    )
    trials[1].approvals = HumanGrade(
        requested=1, approved=1, correct_proposals=0, accurate_decisions=0, unnecessary=1
    )
    trials[2].approvals = HumanGrade(requested=1, pending=1, correct_proposals=1)
    trials[0].human_wait_ms = 15
    summary = summarize(trials, {**metadata(), "config": "gate_hitl"})
    human = summary["approvals"]
    assert human["approval_rate"] == "3/8"
    assert human["acceptance_rate"] == "2/3"
    assert human["proposal_correct_rate"] == "1/2"
    assert human["decision_accuracy"] == "2/3"
    assert human["unnecessary_rate"] == "1/4" and human["pending"] == 1
    assert summary["latency_ms"]["human_wait"] == 15
