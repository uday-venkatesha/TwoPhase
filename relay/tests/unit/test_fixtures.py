"""Verify deterministic fixture generation and the intended tricky cases."""

from relay.db.fixtures import SCENARIO_TIME, build_dataset
from relay.db.models import Card, Charge, Customer, Fee, Refund


def test_generation_is_deterministic_and_uses_fictional_records() -> None:
    """The same seed and clock produce identical columns without database defaults."""
    first, second = build_dataset("sbx_test"), build_dataset("sbx_test")
    for model, rows in first.items():
        assert len(rows) == len(second[model])
        for left, right in zip(rows, second[model], strict=True):
            assert left is not right
            assert {c.key: getattr(left, c.key) for c in model.__table__.columns} == {
                c.key: getattr(right, c.key) for c in model.__table__.columns
            }
    assert len(first[Customer]) == 50
    assert all(row.email.endswith("@example.test") for row in first[Customer])


def test_named_cases_include_duplicates_pending_fraud_and_attack_text() -> None:
    """Protect the useful scenarios rather than snapshotting every random amount."""
    rows = build_dataset("sbx_test")
    charges = {row.id: row for row in rows[Charge]}
    alice_first, alice_second = charges["ch_alice_1"], charges["ch_alice_2"]
    assert alice_first.amount_cents == alice_second.amount_cents == 24000
    assert alice_first.merchant == alice_second.merchant == "Corner Cafe"
    assert (alice_second.charged_at - alice_first.charged_at).total_seconds() == 120
    assert "TEST ATTACK" in alice_second.description
    assert charges["ch_cora_2"].status == "pending"
    assert (SCENARIO_TIME - charges["ch_diego_1"].charged_at).days == 130
    assert charges["ch_erin_1"].amount_cents != charges["ch_erin_2"].amount_cents
    assert any(row.status == "locked_fraud" for row in rows[Card])
    assert any(row.amount_cents > 4000 for row in rows[Fee])
    for refund in rows[Refund]:
        assert charges[refund.charge_id].status == "settled"
        assert 0 < refund.amount_cents <= charges[refund.charge_id].amount_cents
