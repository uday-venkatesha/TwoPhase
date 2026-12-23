"""Challenge recorded approval grants without trusting human decisions to override hard rules."""

from datetime import timedelta

import pytest

from relay.policy.gate import decide
from relay.policy.types import ApprovalGrant
from tests.unit.test_policy_gate import NOW, OWNER, POLICY, consent, example, rules


def approved(action, state, *, role="approver", reviewed=("P-06", "P-07", "P-09", "P-10")):
    """Create a hypothetical exact recorded grant; production loads this only from database rows."""
    return state.model_copy(
        update={
            "approval": ApprovalGrant(
                **OWNER,
                proposal_key=action.key,
                tool=action.tool,
                arguments=action.arguments,
                role=role,
                reviewed_rules=reviewed,
                approved_at=NOW + timedelta(seconds=2),
            )
        }
    )


def test_approval_cannot_replace_customer_confirmation_or_override_hard_denial():
    """An approving person cannot consent for the customer or permit an over-refund."""
    action, state, facts = example(amount=24000)
    state = approved(action, state)
    assert rules(decide(action, state, facts, POLICY)) == {"P-03"}
    state = consent(action, state)
    assert decide(action, state, facts, POLICY).verdict == "allow"
    bad = action.model_copy(update={"arguments": {**action.arguments, "amount_cents": 2000000}})
    assert (
        decide(bad, approved(bad, consent(bad, state), role="supervisor"), facts, POLICY).verdict
        == "deny"
    )


@pytest.mark.parametrize(
    "change",
    [
        {"customer_id": "cus_other"},
        {"sandbox_id": "sbx_other"},
        {"proposal_key": "other"},
        {"tool": "reverse_fee"},
        {"arguments": {}},
        {"approved_at": NOW},
        {"reviewed_rules": ()},
    ],
)
def test_grants_bind_identity_exact_proposal_time_and_reviewed_rules(change):
    """Matching a tool name alone never supplies approval."""
    action, state, facts = example(amount=24000, confirmed=True)
    state = approved(action, state)
    state = state.model_copy(update={"approval": state.approval.model_copy(update=change)})
    assert "P-06" in rules(decide(action, state, facts, POLICY))


def test_supervisor_tier_and_new_untrusted_exposure_require_appropriate_review():
    """A changed aggregate tier or previously unreviewed content invalidates a weaker grant."""
    action, state, facts = example(amount=100001, confirmed=True)
    assert "P-06" in rules(decide(action, approved(action, state), facts, POLICY))
    assert (
        decide(action, approved(action, state, role="supervisor"), facts, POLICY).verdict == "allow"
    )
    action, state, facts = example(amount=24000, confirmed=True)
    state = approved(action, state, reviewed=("P-06",)).model_copy(update={"untrusted_seen": True})
    assert rules(decide(action, state, facts, POLICY)) == {"P-07"}


def test_fraud_unlock_requires_recorded_supervisor_even_after_confirmation():
    """Human authority remains a verified role, not the mere presence of an approval."""
    action, state, facts = example(tool="unlock_card", confirmed=True)
    facts = facts.model_copy(
        update={"cards": (facts.cards[0].model_copy(update={"status": "locked_fraud"}),)}
    )
    assert "P-09" in rules(decide(action, approved(action, state), facts, POLICY))
    assert (
        decide(action, approved(action, state, role="supervisor"), facts, POLICY).verdict == "allow"
    )
