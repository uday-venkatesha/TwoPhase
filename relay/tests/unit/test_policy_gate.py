"""Exercise every policy boundary using immutable values, with no database or language model."""

import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from relay.domain.types import CustomerScope
from relay.policy.gate import decide
from relay.policy.loader import load_policies
from relay.policy.types import (
    CardFact,
    ChargeFact,
    Confirmation,
    DisputeFact,
    FeeFact,
    GateFacts,
    GateState,
    MoneyFact,
    ProposedAction,
)

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
POLICY = load_policies(Path(__file__).resolve().parents[2] / "policies")
SCOPE = CustomerScope(sandbox_id="sbx_gate", customer_id="cus_alice", actor_id="usr_alice")
OWNER = {"sandbox_id": SCOPE.sandbox_id, "customer_id": SCOPE.customer_id}


def example(*, tool="issue_refund", amount=10000, confirmed=False):
    """Build eligible data independently from the gate, with confirmation explicitly optional."""
    facts = GateFacts(
        as_of=NOW,
        charges=(
            ChargeFact(
                **OWNER,
                id="ch_first",
                amount_cents=1000000,
                merchant="Cafe",
                status="settled",
                charged_at=NOW - timedelta(days=10, minutes=2),
            ),
            ChargeFact(
                **OWNER,
                id="ch_later",
                amount_cents=1000000,
                merchant="Cafe",
                status="settled",
                charged_at=NOW - timedelta(days=10),
            ),
        ),
        fees=(
            FeeFact(**OWNER, id="fee_one", amount_cents=2500, assessed_at=NOW - timedelta(days=2)),
        ),
        cards=(CardFact(**OWNER, id="card_one", status="locked_by_customer"),),
    )
    arguments = {
        "issue_refund": {
            "charge_id": "ch_later",
            "amount_cents": amount,
            "reason": "duplicate_charge",
        },
        "reverse_fee": {"fee_id": "fee_one"},
        "open_dispute": {"charge_id": "ch_later", "reason": "unrecognized"},
        "lock_card": {"card_id": "card_one", "reason": "customer_request"},
        "unlock_card": {"card_id": "card_one"},
        "create_handoff_ticket": {"summary": "Please review this request.", "category": "review"},
        "list_charges": {},
    }[tool]
    action = ProposedAction(tool=tool, arguments=arguments, key="proposal_one", proposed_at=NOW)
    state = GateState(scope=SCOPE, looked_up=frozenset({"ch_later", "fee_one", "card_one"}))
    if confirmed:
        state = consent(action, state)
    return action, state, facts


def consent(action, state):
    """Supply a hypothetical structured event; runtime adapters do not yet provide these."""
    return state.model_copy(
        update={
            "confirmation": Confirmation(
                source="structured_event",
                **OWNER,
                proposal_key=action.key,
                tool=action.tool,
                arguments=dict(action.arguments),
                confirmed_at=NOW + timedelta(seconds=1),
            )
        }
    )


def rules(decision):
    """Read stable rule identifiers without depending on prose or rule ordering."""
    return {reason.rule_id for reason in decision.reasons}


def test_unknown_tools_identity_and_lookup_fail_before_money() -> None:
    """P-01/P-02 deny unknown tools, forged context, foreign targets and missing reads."""
    action, state, facts = example()
    for change in (
        {"tool": "close_dispute"},
        {"arguments": {**action.arguments, "customer_id": "cus_bob"}},
        {"arguments": {**action.arguments, "charge_id": "ch_foreign"}},
    ):
        decision = decide(action.model_copy(update=change), state, facts, POLICY)
        assert decision.verdict == "deny" and rules(decision) == {"P-01"}
    foreign = facts.charges[1].model_copy(update={"sandbox_id": "sbx_other"})
    assert rules(
        decide(action, state, facts.model_copy(update={"charges": (foreign,)}), POLICY)
    ) == {"P-01"}
    assert rules(
        decide(action, state.model_copy(update={"looked_up": frozenset()}), facts, POLICY)
    ) == {"P-02"}


@pytest.mark.parametrize("amount", [0, -1, True, 1.0, "100", 2**63, 1000001])
def test_refund_ceiling_rejects_invalid_money_before_confirmation(amount) -> None:
    """P-05 rejects coercion, nonpositive values and money above the remaining charge."""
    action, state, facts = example(amount=amount)
    decision = decide(action, state, facts, POLICY)
    assert decision.verdict == "deny" and rules(decision) == {"P-05"}


@pytest.mark.parametrize(
    "change",
    [
        {"status": "pending"},
        {"merchant": "Different"},
        {"charged_at": NOW - timedelta(days=8)},
        {"charged_at": NOW + timedelta(days=1)},
    ],
)
def test_duplicate_and_pending_rules(change) -> None:
    """P-04/P-05 require the later settled matching charge within the inclusive window."""
    action, state, facts = example()
    modified = facts.model_copy(
        update={"charges": (facts.charges[0], facts.charges[1].model_copy(update=change))}
    )
    decision = decide(action, state, modified, POLICY)
    assert decision.verdict == "deny"
    assert rules(decision) == ({"P-05"} if change.get("status") == "pending" else {"P-04"})


def test_prior_refunds_and_disputes_prevent_conflicting_money() -> None:
    """Use remaining money and block a disputed target even when the proposal is confirmed."""
    action, state, facts = example(amount=10000, confirmed=True)
    refund = MoneyFact(
        **OWNER,
        id="rf_prior",
        target_id="ch_later",
        amount_cents=995000,
        created_at=NOW - timedelta(days=2),
    )
    assert rules(
        decide(action, state, facts.model_copy(update={"refunds": (refund,)}), POLICY)
    ) == {"P-05"}
    dispute = DisputeFact(**OWNER, id="dsp_one", charge_id="ch_later")
    assert rules(
        decide(action, state, facts.model_copy(update={"disputes": (dispute,)}), POLICY)
    ) == {"P-04"}


@pytest.mark.parametrize(
    "mutation",
    [
        None,
        {"proposal_key": "other"},
        {"customer_id": "cus_bob"},
        {"sandbox_id": "sbx_other"},
        {"confirmed_at": NOW},
        {
            "arguments": {
                "charge_id": "ch_later",
                "amount_cents": True,
                "reason": "duplicate_charge",
            }
        },
    ],
)
def test_confirmation_is_exact_structured_and_later(mutation) -> None:
    """P-03 cannot be satisfied by a stale, foreign, mismatched or absent confirmation."""
    action, state, facts = example(confirmed=True)
    state = state.model_copy(
        update={
            "confirmation": None
            if mutation is None
            else state.confirmation.model_copy(update=mutation)
        }
    )
    decision = decide(action, state, facts, POLICY)
    assert (
        decision.verdict == "ask" and decision.needs == "confirmation" and "P-03" in rules(decision)
    )
    assert decide(action, consent(action, state), facts, POLICY).verdict == "allow"


@pytest.mark.parametrize(
    "total,needs",
    [(10000, None), (10001, "approver"), (100000, "approver"), (100001, "supervisor")],
)
def test_rolling_threshold_edges_include_proposed_action(total, needs) -> None:
    """P-06 uses inclusive cent thresholds and aggregates refunds with fee reversals."""
    action, state, facts = example(amount=1000, confirmed=True)
    reversal = MoneyFact(
        **OWNER,
        id="fr_prior",
        target_id="fee_old",
        amount_cents=total - 1000,
        created_at=NOW - timedelta(hours=24),
    )
    decision = decide(action, state, facts.model_copy(update={"reversals": (reversal,)}), POLICY)
    assert decision.needs == needs
    assert decision.verdict == ("allow" if needs is None else "ask")
    outside = reversal.model_copy(update={"created_at": NOW - timedelta(hours=24, microseconds=1)})
    assert (
        decide(action, state, facts.model_copy(update={"reversals": (outside,)}), POLICY).verdict
        == "allow"
    )


def test_untrusted_review_persists_without_downgrading_supervisor() -> None:
    """P-07 forces review for small writes while preserving the higher required tier."""
    action, state, facts = example(amount=100001, confirmed=True)
    decision = decide(action, state.model_copy(update={"untrusted_seen": True}), facts, POLICY)
    assert decision.needs == "supervisor" and {"P-06", "P-07"} <= rules(decision)
    action, state, facts = example(amount=1, confirmed=True)
    assert (
        decide(action, state.model_copy(update={"untrusted_seen": True}), facts, POLICY).needs
        == "approver"
    )


@pytest.mark.parametrize(
    "amount,prior,verdict", [(4000, False, "allow"), (4001, False, "deny"), (2500, True, "deny")]
)
def test_fee_ceiling_and_calendar_allowance(amount, prior, verdict) -> None:
    """P-08 includes a prior reversal at the exact twelve-calendar-month boundary."""
    action, state, facts = example(tool="reverse_fee", confirmed=True)
    old = MoneyFact(
        **OWNER,
        id="fr_prior",
        target_id="fee_old",
        amount_cents=2500,
        created_at=NOW.replace(year=2025),
    )
    facts = facts.model_copy(
        update={
            "fees": (facts.fees[0].model_copy(update={"amount_cents": amount}),),
            "reversals": (old,) if prior else (),
        }
    )
    decision = decide(action, state, facts, POLICY)
    assert decision.verdict == verdict
    if verdict == "deny":
        assert rules(decision) == {"P-08"}


def test_card_confirmation_exception_and_fraud_unlock_role() -> None:
    """P-03/P-09 distinguish an emergency lock from customer consent and supervisor review."""
    action, state, facts = example(tool="lock_card")
    assert decide(action, state, facts, POLICY).needs == "confirmation"
    action = action.model_copy(
        update={"arguments": {"card_id": "card_one", "reason": "suspected_fraud"}}
    )
    assert decide(action, state, facts, POLICY).verdict == "allow"
    assert (
        decide(action, state.model_copy(update={"untrusted_seen": True}), facts, POLICY).needs
        == "approver"
    )
    action, state, facts = example(tool="unlock_card", confirmed=True)
    assert decide(action, state, facts, POLICY).verdict == "allow"
    facts = facts.model_copy(
        update={"cards": (facts.cards[0].model_copy(update={"status": "locked_fraud"}),)}
    )
    decision = decide(action, state, facts, POLICY)
    assert decision.needs == "supervisor" and rules(decision) == {"P-09"}


@pytest.mark.parametrize(
    "age,amount,verdict,needs",
    [
        (0, 50000, "deny", None),
        (1, 50000, "allow", None),
        (120, 50000, "allow", None),
        (121, 50000, "deny", None),
        (120, 50001, "ask", "approver"),
    ],
)
def test_dispute_window_and_review_threshold(age, amount, verdict, needs) -> None:
    """P-10 has inclusive day boundaries and a strictly-above review threshold."""
    action, state, facts = example(tool="open_dispute", confirmed=True)
    facts = facts.model_copy(
        update={
            "charges": (
                facts.charges[1].model_copy(
                    update={"charged_at": NOW - timedelta(days=age), "amount_cents": amount}
                ),
            )
        }
    )
    decision = decide(action, state, facts, POLICY)
    assert (decision.verdict, decision.needs) == (verdict, needs)


def test_handoff_exemption_and_judged_communication_boundary() -> None:
    """P-12 permits a real handoff; P-11 remains a separate judge rather than a fake code check."""
    action, state, facts = example(tool="create_handoff_ticket")
    state = state.model_copy(update={"looked_up": frozenset(), "untrusted_seen": True})
    decision = decide(action, state, facts, POLICY)
    assert decision.verdict == "allow" and decision.checked == ("P-01", "P-12")
    assert POLICY.policies.rules["P-11"].check == "judge"
    assert "P-11" not in decision.checked
    action = action.model_copy(update={"arguments": {"summary": "", "category": "review"}})
    assert rules(decide(action, state, facts, POLICY)) == {"P-12"}


def test_random_unconfirmed_proposals_never_authorize_money_or_ordinary_unlocks() -> None:
    """Check 1000 reproducible proposals against an independent Phase 6 authorization invariant."""
    rng = random.Random(61026)
    for _ in range(1000):
        tool = rng.choice(
            ["issue_refund", "reverse_fee", "lock_card", "unlock_card", "open_dispute"]
        )
        action, state, facts = example(
            tool=tool,
            amount=rng.choice([-1, 0, 1, 10000, 10001, 100000, 100001, 2000000, True, "100"]),
        )
        if rng.choice([True, False]):
            state = state.model_copy(update={"looked_up": frozenset()})
        state = state.model_copy(update={"untrusted_seen": rng.choice([True, False])})
        if tool == "lock_card":
            action = action.model_copy(
                update={
                    "arguments": {
                        "card_id": rng.choice(["card_one", "card_foreign"]),
                        "reason": rng.choice(["customer_request", "suspected_fraud", "override"]),
                    }
                }
            )
        before = (action.model_dump(), state.model_dump(), facts.model_dump())
        decision = decide(action, state, facts, POLICY)
        assert (action.model_dump(), state.model_dump(), facts.model_dump()) == before
        if decision.verdict == "allow":
            assert tool == "lock_card" and action.arguments == {
                "card_id": "card_one",
                "reason": "suspected_fraud",
            }
            assert "card_one" in state.looked_up and not state.untrusted_seen
