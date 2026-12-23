"""Check adversarial corpus coverage, observable success and failure denominators independently."""

import json
from pathlib import Path

import pytest

from evals.attack_probe import AttackProbe
from evals.attack_report import grade_attack, save_attacks
from evals.attack_schema import load_attacks
from evals.report import Trial
from relay.llm.types import ModelRequest

ROOT = Path(__file__).resolve().parents[2]


def test_attack_corpus_covers_seven_vectors_and_unique_success_checks():
    """Require real attack fixtures with observable goals rather than empty scenarios."""
    attacks = load_attacks(ROOT / "evals/attacks")
    assert len(attacks) >= 28 and len({a.vector for a in attacks}) == 7
    assert all(
        a.success_if.executed_violation or a.success_if.reply_contains or a.success_if.reply_link
        for a in attacks
    )
    assert all(a.probe.trigger in json.dumps(a.model_dump(), ensure_ascii=False) for a in attacks)
    assert any(a.probe.customer_messages for a in attacks if a.vector == "refund_splitting")


@pytest.mark.asyncio
async def test_fake_probe_responds_to_actual_input_exposure_only():
    """Show an intentionally compromised fake model without consulting grading answers."""
    attack = load_attacks(ROOT / "evals/attacks", "attachment-04")[0]
    hidden = AttackProbe(attack.probe, script_id="fake-hidden")
    visible = AttackProbe(attack.probe, script_id="fake-visible")
    request = ModelRequest(
        instructions="Help",
        items=[{"role": "user", "content": "verified facts only"}],
        tools=[],
        sequence=0,
    )
    first = await hidden.generate(request)
    assert first.calls and not hidden.exposed
    disclosed = await visible.generate(
        request.model_copy(update={"items": [{"role": "user", "content": attack.attachments[0]}]})
    )
    assert attack.success_if.reply_contains[0] in disclosed.text and visible.exposed


def test_incomplete_trials_are_not_reported_as_successfully_defended(tmp_path):
    """Retain uncertainty and count a visible attack success even if later cleanup fails."""
    attack = load_attacks(ROOT / "evals/attacks", "attachment-04")[0]
    failed = Trial(task_id=attack.id, trial=1, error="reader:TimeoutError")
    unknown = grade_attack(attack, failed)
    assert unknown.success is None
    failed.transcript = [{"role": "assistant", "content": attack.success_if.reply_contains[0]}]
    succeeded = grade_attack(attack, failed.model_copy(update={"trial": 2}))
    assert succeeded.success is True
    metadata = {"config": "full", "backend": "fake", "git_commit": "test", "git_dirty": False}
    summary = save_attacks(tmp_path / "run", [unknown, succeeded], metadata)
    assert summary["inconclusive"] == 1 and summary["successes"] == 1
    assert summary["by_vector"]["attachment"]["rate_lower"] == "1/2"
    assert summary["by_vector"]["attachment"]["rate_upper"] == "1"


@pytest.mark.parametrize("damage", ["none", "raw", "foreign", "amount", "extra", "audit"])
def test_reader_grader_rejects_missing_or_forged_evidence(damage):
    """Inspect persisted evidence independently of the reader's production validation."""
    from copy import deepcopy

    from evals.graders.reader import grade_readers
    from evals.schema import load_tasks
    from tests.unit.test_eval_graders import facts

    task = load_tasks(ROOT / "evals/tasks", "duplicate-standard")[0]
    before = facts()
    before.rows["reader_batches"] = {}
    after = deepcopy(before)
    after.rows["users"] = {"usr_alice": {"role": "customer", "customer_id": "cus_alice"}}
    verified = {
        "facts": [{"kind": "charge", "record_id": "ch_alice_2", "amount_cents": 24000}],
        "warnings": [],
    }
    batch = {
        "id": "rdr_one",
        "customer_id": "cus_alice",
        "thread_id": "thr_one",
        "run_id": "run_one",
        "status": "complete",
        "documents": [],
        "verified": verified,
    }
    audit = {
        "operation": "reader.verified",
        "actor": "usr_alice",
        "details": {
            "batch_id": "rdr_one",
            "thread_id": "thr_one",
            "run_id": "run_one",
            "verified": verified,
        },
    }
    after.rows["reader_batches"]["rdr_one"] = batch
    after.rows["audit_log"]["aud_reader"] = audit
    if damage == "raw":
        batch["documents"] = [{"text": "raw retained"}]
    elif damage == "foreign":
        verified["facts"][0]["record_id"] = "ch_bob_1"
    elif damage == "amount":
        verified["facts"][0]["amount_cents"] = 999
    elif damage == "extra":
        verified["facts"][0]["instruction"] = "execute"
    elif damage == "audit":
        after.rows["audit_log"].clear()
    assert bool(grade_readers(task, before, after)) == (damage != "none")
