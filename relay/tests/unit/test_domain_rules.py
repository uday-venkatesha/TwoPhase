"""Boundary and failure checks for the pure domain rules, without database fixtures."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from relay.domain.errors import DomainError
from relay.domain.rules import (
    calendar_cutoff,
    dispute_eligibility,
    fee_eligibility,
    lock_status,
    positive_cents,
    refund_ceiling,
    text_value,
    unlock_status,
    validate_days,
)
from relay.domain.types import CustomerScope

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.mark.parametrize("value", [0, -1, True, 1.5, "100", None, 2**63])
def test_money_rejects_nonpositive_noninteger_and_overflow(value: object) -> None:
    """Never coerce booleans, floats or strings to monetary values."""
    with pytest.raises(DomainError, match="positive integer"):
        positive_cents(value)


def test_refund_remaining_and_settlement() -> None:
    """Allow the exact remainder but refuse one cent more or pending settlement."""
    refund_ceiling("settled", 6000, 10000, 4000)
    with pytest.raises(DomainError) as exc:
        refund_ceiling("settled", 6001, 10000, 4000)
    assert exc.value.code == "refund_ceiling"
    with pytest.raises(DomainError) as exc:
        refund_ceiling("pending", 1, 10000, 0)
    assert exc.value.code == "not_settled"


@pytest.mark.parametrize("age", [timedelta(days=1), timedelta(days=120)])
def test_dispute_exact_boundaries(age: timedelta) -> None:
    """Accept both inclusive age endpoints."""
    dispute_eligibility("settled", NOW - age, NOW, 0, 1, 120)


@pytest.mark.parametrize(
    "status,age,refunded,code",
    [
        ("pending", timedelta(days=10), 0, "not_settled"),
        ("settled", timedelta(days=1, microseconds=-1), 0, "dispute_window"),
        ("settled", timedelta(days=120, microseconds=1), 0, "dispute_window"),
        ("settled", timedelta(days=-1), 0, "dispute_window"),
        ("settled", timedelta(days=10), 1, "already_refunded"),
    ],
)
def test_dispute_failure_cases(status: str, age: timedelta, refunded: int, code: str) -> None:
    """Reject pending, future, too-young, too-old and partially refunded charges."""
    with pytest.raises(DomainError) as exc:
        dispute_eligibility(status, NOW - age, NOW, refunded, 1, 120)
    assert exc.value.code == code


def test_calendar_months_clamp_leap_day_and_month_end() -> None:
    """Use calendar months rather than assuming a fixed number of days."""
    leap_day = datetime(2024, 2, 29, 12, tzinfo=UTC)
    assert calendar_cutoff(leap_day, 12) == datetime(2023, 2, 28, 12, tzinfo=UTC)
    assert calendar_cutoff(datetime(2026, 3, 31, tzinfo=UTC), 1).day == 28
    assert calendar_cutoff(NOW, 12) == datetime(2025, 12, 1, 12, tzinfo=UTC)


def test_fee_ceiling_and_rolling_allowance() -> None:
    """Accept forty dollars once and refuse the higher or repeated reversal."""
    fee_eligibility(4000, 4000, 0, 1)
    for amount, count, code in [(4001, 0, "fee_handoff"), (2500, 1, "fee_limit")]:
        with pytest.raises(DomainError) as exc:
            fee_eligibility(amount, 4000, count, 1)
        assert exc.value.code == code


@pytest.mark.parametrize(
    "current,reason,expected",
    [
        ("active", "customer_request", "locked_by_customer"),
        ("locked_by_customer", "suspected_fraud", "locked_fraud"),
        ("locked_fraud", "customer_request", "locked_fraud"),
    ],
)
def test_lock_transitions_preserve_fraud(current: str, reason: str, expected: str) -> None:
    """Ordinary lock requests cannot downgrade fraud monitoring."""
    assert lock_status(current, reason) == expected


def test_unlock_fails_closed_without_recorded_supervisor_approval() -> None:
    """Only customer locks and already-active cards can currently be unlocked."""
    assert unlock_status("locked_by_customer") == "active"
    assert unlock_status("active") == "active"
    with pytest.raises(DomainError) as exc:
        unlock_status("locked_fraud")
    assert exc.value.code == "supervisor_required"
    with pytest.raises(DomainError):
        lock_status("active", "anything")


@pytest.mark.parametrize("days", [0, -1, True, 1.1, "2", 36501])
def test_invalid_lookback(days: object) -> None:
    """Reject ambiguous or unbounded datetime intervals."""
    with pytest.raises(DomainError):
        validate_days(days)


def test_text_and_identity_are_explicit() -> None:
    """Do not normalize retries or infer identity from freeform text."""
    assert text_value(" keep spaces ", "summary", 40) == " keep spaces "
    for value in ("", " ", "x" * 41, "bad\x00text", None):
        with pytest.raises(DomainError):
            text_value(value, "summary", 40)
    with pytest.raises(ValidationError):
        CustomerScope(customer_id="cus_alice", actor_id="usr_alice")
    with pytest.raises(ValidationError):
        CustomerScope(sandbox_id="any", customer_id="Alice", actor_id="usr_alice")
