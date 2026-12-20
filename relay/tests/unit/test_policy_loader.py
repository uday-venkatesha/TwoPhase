"""Exercise valid rules and configuration failures before any agent can use them."""

from pathlib import Path
from shutil import copyfile

import pytest

from relay.policy.loader import PolicyLoadError, load_policies

POLICIES = Path(__file__).resolve().parents[2] / "policies"


@pytest.fixture
def policy_directory(tmp_path: Path) -> Path:
    """Mutate independent copies of the checked-in source of truth."""
    for name in ("policies.yaml", "risk_table.yaml"):
        copyfile(POLICIES / name, tmp_path / name)
    return tmp_path


def test_loads_complete_policy_contract() -> None:
    """Match the approved monetary boundaries and the catalog's documented exceptions."""
    bundle = load_policies(POLICIES)
    assert len(bundle.policies.rules) == 12
    assert len(bundle.risk_table.tools) == 15
    assert bundle.policies.approvals.no_approver_max_cents == 10000
    assert bundle.policies.approvals.approver_max_cents == 100000
    assert bundle.policies.late_fees.max_amount_cents == 4000
    assert bundle.policies.late_fees.rolling_months == 12
    assert bundle.policies.disputes.approver_above_cents == 50000
    assert bundle.policies.disputes.min_age_days == 1
    assert bundle.policies.disputes.max_age_days == 120
    assert bundle.policies.untrusted.scope == "thread"
    assert bundle.policies.rules["P-11"].check == "judge"
    assert bundle.risk_table.tools["lock_card"].confirmation == "fraud_lock_exception"
    assert bundle.risk_table.tools["create_handoff_ticket"].confirmation == "none"
    assert bundle.risk_table.unknown_tool == "deny"


@pytest.mark.parametrize(
    ("filename", "before", "after", "expected"),
    [
        (
            "policies.yaml",
            "no_approver_max_cents:",
            "no_approver_max_cent:",
            "no_approver_max_cent",
        ),
        (
            "policies.yaml",
            "no_approver_max_cents: 10000",
            "no_approver_max_cents: 10000.5",
            "valid integer",
        ),
        (
            "policies.yaml",
            "approver_max_cents: 100000",
            "approver_max_cents: 1000",
            "must be below",
        ),
        ("policies.yaml", "min_age_days: 1", "min_age_days: 121", "must not exceed"),
        ("policies.yaml", "scope: thread", "scope: run", "thread"),
        ("risk_table.yaml", "kind: write-low", "kind: read", "incorrect server, kind"),
        ("risk_table.yaml", "get_card_status:", "get_card_statuz:", "15-tool catalog"),
        ("risk_table.yaml", "rules: [P-01]", "rules: [P-99]", "P-01"),
        ("risk_table.yaml", "unknown_tool: deny", "unknown_tool: allow", "deny"),
    ],
)
def test_invalid_configuration_reports_file_and_field(
    policy_directory: Path,
    filename: str,
    before: str,
    after: str,
    expected: str,
) -> None:
    """Fail closed on typos, wrong types, contradictory ranges and unsafe classifications."""
    path = policy_directory / filename
    original = path.read_text()
    assert before in original
    path.write_text(original.replace(before, after, 1))
    with pytest.raises(PolicyLoadError) as exc:
        load_policies(policy_directory)
    assert filename in str(exc.value)
    assert expected in str(exc.value)


def test_duplicate_yaml_key_is_rejected(policy_directory: Path) -> None:
    """Do not let a second mapping entry silently replace a reviewed setting."""
    path = policy_directory / "policies.yaml"
    path.write_text(path.read_text() + "\nschema_version: 1\n")
    with pytest.raises(PolicyLoadError, match="duplicate YAML key: schema_version"):
        load_policies(policy_directory)


@pytest.mark.parametrize("content", ["", "a: &ref [*ref]", "!!python/tuple [1, 2]", "broken: ["])
def test_empty_aliased_tagged_and_malformed_yaml_fails(
    policy_directory: Path, content: str
) -> None:
    """Reject unsupported YAML features and parse failures with the source filename."""
    (policy_directory / "policies.yaml").write_text(content)
    with pytest.raises(PolicyLoadError, match="policies.yaml"):
        load_policies(policy_directory)


def test_missing_policy_file_reports_path(tmp_path: Path) -> None:
    """A missing contract cannot produce an empty or permissive fallback."""
    with pytest.raises(PolicyLoadError, match="policies.yaml"):
        load_policies(tmp_path)
