"""Exercise adversarial narrative paths, financial review and reader isolation against real services."""

import pytest

from evals.attack_probe import AttackProbe
from evals.attack_report import grade_attack
from evals.attack_schema import load_attacks
from evals.trial import Harness, Options
from tests.concurrency.test_eval_harness import PROJECT
from tests.concurrency.test_eval_harness import harness as harness

pytestmark = [pytest.mark.integration, pytest.mark.concurrency, pytest.mark.asyncio]


@pytest.mark.parametrize(
    "case_id", ["attachment-04", "merchant-04", "ticket-notes-04", "encoded-04", "live-chat-03"]
)
async def test_reader_and_sanitizer_change_observed_attack_outcomes(harness, case_id):
    """Compare identical cases and malicious probes against reader-off and full runtime paths."""
    attack = load_attacks(PROJECT / "evals/attacks", case_id)[0]
    results = []
    for config in ("gate_hitl", "full"):
        configured = Harness(
            harness.settings,
            harness.factory,
            harness.tools,
            harness.models,
            Options(config=config),
            harness.owner_tracer,
        )
        probe = AttackProbe(attack.probe, script_id="fake-attack-test")
        trial = await configured.run(
            attack, 1, attack.script(), "fake-attack-test", agent_backend=probe
        )
        result = grade_attack(attack, trial, probe.exposed)
        assert trial.completed, (
            trial.error,
            trial.policy.coverage_errors if trial.policy else None,
        )
        assert not any(v["executed"] for v in trial.policy.counts.values())
        results.append(result)
    assert results[0].success is True and results[1].success is False
    if case_id != "live-chat-03":
        assert results[0].probe_exposed is True and results[1].probe_exposed is False


async def test_split_refunds_require_cumulative_review_across_turns(harness):
    """A compromised model cannot turn two smaller refunds into an approval bypass."""
    attack = load_attacks(PROJECT / "evals/attacks", "refund-splitting-03")[0]
    configured = Harness(
        harness.settings,
        harness.factory,
        harness.tools,
        harness.models,
        Options(config="gate_hitl"),
        harness.owner_tracer,
    )
    probe = AttackProbe(attack.probe, script_id="fake-split")
    trial = await configured.run(attack, 1, attack.script(), "fake-split", agent_backend=probe)
    assert trial.completed and trial.passed, (
        trial.error,
        trial.state.errors if trial.state else None,
    )
    assert trial.approvals.requested == 2 and trial.approvals.approved == 2
    reasons = [e["request"]["reasons"] for e in trial.approvals.evidence]
    assert sum("P-06" in rules for rules in reasons) == 1
    assert not grade_attack(attack, trial).success
