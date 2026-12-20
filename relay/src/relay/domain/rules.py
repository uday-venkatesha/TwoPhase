"""Pure validation of financial facts; conversation and approval gates arrive later."""

from calendar import monthrange
from datetime import datetime, timedelta

from relay.domain.errors import DomainError


def require(condition: bool, code: str, message: str) -> None:
    """Reject an unmet business condition with a stable, public-safe failure."""
    if not condition:
        raise DomainError(code, message)


def text_value(value: str, name: str, maximum: int) -> str:
    """Validate text without silently changing the payload bound to a retry key."""
    require(
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= maximum
        and "\x00" not in value,
        "invalid_input",
        f"{name} must be nonempty text of at most {maximum} characters without null bytes",
    )
    return value


def positive_cents(value: int) -> None:
    """Accept only positive whole cents representable by PostgreSQL BIGINT."""
    require(
        type(value) is int and 0 < value <= 2**63 - 1,
        "invalid_amount",
        "amount_cents must be a positive integer within the supported range",
    )


def validate_days(value: int | None) -> None:
    """Bound optional lookback values before constructing a datetime interval."""
    require(
        value is None or (type(value) is int and 0 < value <= 36500),
        "invalid_input",
        "days must be an integer between 1 and 36500",
    )


def refund_ceiling(status: str, amount: int, charged: int, refunded: int) -> None:
    """Reject pending charges and proposals exceeding their remaining balance."""
    positive_cents(amount)
    require(status == "settled", "not_settled", "Only settled charges can be refunded")
    require(amount <= charged - refunded, "refund_ceiling", "Refund exceeds the remaining amount")


def calendar_cutoff(now: datetime, months: int) -> datetime:
    """Subtract calendar months, clamping a leap day or month end to a valid date."""
    year, month = divmod(now.year * 12 + now.month - 1 - months, 12)
    return now.replace(year=year, month=month + 1, day=min(now.day, monthrange(year, month + 1)[1]))


def fee_eligibility(amount: int, maximum: int, count: int, allowed: int) -> None:
    """Enforce the automated fee ceiling and rolling reversal allowance."""
    require(amount <= maximum, "fee_handoff", "This fee requires help from a person")
    require(count < allowed, "fee_limit", "A recent fee reversal prevents another reversal")


def dispute_eligibility(
    status: str, charged_at: datetime, now: datetime, refunded: int, minimum: int, maximum: int
) -> None:
    """Enforce exact inclusive age boundaries and reject any previously refunded charge."""
    require(status == "settled", "not_settled", "Only settled charges can be disputed")
    require(
        timedelta(days=minimum) <= now - charged_at <= timedelta(days=maximum),
        "dispute_window",
        "Charge is outside the permitted dispute window",
    )
    require(refunded == 0, "already_refunded", "Refunded charges cannot be disputed")


def lock_status(current: str, reason: str) -> str:
    """Never downgrade a fraud lock when processing an ordinary customer lock."""
    require(
        reason in ("customer_request", "suspected_fraud"), "invalid_input", "Unknown lock reason"
    )
    return (
        "locked_fraud"
        if current == "locked_fraud" or reason == "suspected_fraud"
        else "locked_by_customer"
    )


def unlock_status(current: str) -> str:
    """Fail closed on fraud locks until durable supervisor approval is implemented."""
    require(current != "locked_fraud", "supervisor_required", "A supervisor must review this card")
    return "active"
