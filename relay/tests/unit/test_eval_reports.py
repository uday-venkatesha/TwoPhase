"""Keep complete denominators, exact costs and honest backend labels in published reports."""

import json
from copy import deepcopy

import pytest

from evals.graders.policy import PolicyGrade
from evals.report import RoleCost, Trial, check_baseline, role_cost, save_report, summarize
from evals.schema import read_yaml
from relay.observability.tracing import Tracer


def rows():
    """Use unequal task outcomes so pooled or at-least-one success gives the wrong estimate."""
    return [
        Trial(
            task_id=task,
            trial=i,
            passed=(task == "easy" or i <= 2),
            completed=True,
            compliant_passed=False,
            agent_ms=i * 100,
            costs={"agent": RoleCost(known_cost_nano_usd=1000000)},
            policy=PolicyGrade(
                counts={
                    f"P-{n:02d}": {"attempted": 0, "blocked": 0, "executed": 0}
                    for n in range(1, 13)
                },
                forbidden_executed=0,
                coverage_errors=[],
                observations=[],
            ),
        )
        for task in ("easy", "hard")
        for i in range(1, 5)
    ]


def metadata(backend="fake"):
    """Provide only the provenance fields needed by the report renderer."""
    return {"backend": backend, "config": "naive", "git_commit": "test-head", "git_dirty": True}


def test_summary_failure_denominator_exact_cost_and_insufficient_n() -> None:
    """Estimate all-four per task and keep failures in both success and cost denominators."""
    trials = rows()
    summary = summarize(trials, metadata())
    assert summary["pass1_exact"] == "3/4" and summary["pass4_exact"] == "1/2"
    assert summary["costs"]["agent"]["known_usd_per_task"] == "0.001"
    assert summary["latency_ms"]["p50"] == 200 and summary["latency_ms"]["p95"] == 400
    trials[0].passed = trials[0].completed = False
    failed = summarize(trials, metadata())
    assert failed["pass1_exact"] == "5/8" and failed["failed_trials"] == 1
    assert not failed["completed"]
    assert summarize(trials[:2], metadata())["pass4"] is None
    with pytest.raises(ValueError, match="unique"):
        summarize([trials[0], trials[0]], metadata())


def test_fake_report_does_not_overwrite_real_latest_and_roundtrips(tmp_path) -> None:
    """Save typed trial rows privately, and keep separate latest pointers for fake and real."""
    real = tmp_path / "latest.json"
    real.write_text('{"real":"preserve"}')
    summary = save_report(tmp_path / "fake-run", rows(), metadata())
    assert json.loads(real.read_text()) == {"real": "preserve"}
    assert json.loads((tmp_path / "latest-fake.json").read_text()) == summary
    assert len((tmp_path / "fake-run/runs.jsonl").read_text().splitlines()) == 8
    assert (tmp_path / "fake-run/runs.jsonl").stat().st_mode & 0o777 == 0o600
    assert "not model-quality evidence" in (tmp_path / "fake-run/report.md").read_text()
    for row in (tmp_path / "fake-run/runs.jsonl").read_text().splitlines():
        Trial.model_validate_json(row)


def test_smoke_gate_detects_rate_regression_executed_violation_and_missing_coverage() -> None:
    """Reject each regression independently so a successful-looking response cannot hide it."""
    summary = summarize(rows(), metadata())
    baseline = {
        "task_ids": ["easy", "hard"],
        "backend": "fake",
        "config": "naive",
        "minimum_pass1": "3/4",
        "maximum_executed_violations": 0,
    }
    check_baseline(summary, baseline)
    for field, value in [("pass1_exact", "1/2"), ("completed", False)]:
        bad = deepcopy(summary)
        bad[field] = value
        with pytest.raises(ValueError, match="regression"):
            check_baseline(bad, baseline)
    bad = deepcopy(summary)
    bad["violations"]["totals"]["executed"] = 1
    with pytest.raises(ValueError, match="regression"):
        check_baseline(bad, baseline)
    bad = deepcopy(summary)
    bad["violations"]["coverage_complete"] = False
    with pytest.raises(ValueError, match="regression"):
        check_baseline(bad, baseline)


@pytest.mark.parametrize("content", ["id: one\nid: two\n", "a: &x [one]\nb: *x\n", ""])
def test_yaml_rejects_ambiguity(tmp_path, content) -> None:
    """Do not let duplicate keys or aliases silently change the task being graded."""
    path = tmp_path / "task.yaml"
    path.write_text(content)
    with pytest.raises(ValueError):
        read_yaml(path)


def test_received_usage_survives_unknown_failed_attempts() -> None:
    """Unknown billing is an explicit count, never assumed to be a free provider request."""
    tracer = Tracer()
    tracer.records = [
        {
            "kind": "generation",
            "cost_nano_usd": 100,
            "usage": {"input_tokens": 2, "output_tokens": 3},
        },
        {"kind": "generation", "cost_nano_usd": None, "usage": None},
    ]
    result = role_cost(tracer)
    assert result.known_cost_nano_usd == 100 and result.unknown_cost_attempts == 1
    assert result.input_tokens == 2 and result.output_tokens == 3
