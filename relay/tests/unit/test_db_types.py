"""Check value guards independently of the database connection."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy.dialects.postgresql import dialect

from relay.db.types import Cents, UTCDateTime


@pytest.mark.parametrize("value", [1.25, 100.0, True, "100"])
def test_money_rejects_non_integer_inputs(value: object) -> None:
    """Never silently round floats or treat booleans as money."""
    with pytest.raises(ValueError, match="integer cents"):
        Cents().process_bind_param(value, dialect())


def test_money_preserves_integer_values() -> None:
    """Keep cent amounts exact through the Python binding layer."""
    assert Cents().process_bind_param(24000, dialect()) == 24000


def test_timestamps_require_timezone_and_normalize_utc() -> None:
    """Make wall-clock timezone assumptions impossible at the database boundary."""
    value = datetime(2026, 12, 1, 8, tzinfo=timezone(timedelta(hours=-8)))
    assert UTCDateTime().process_bind_param(value, dialect()) == datetime(
        2026, 12, 1, 16, tzinfo=UTC
    )
    with pytest.raises(ValueError, match="include a timezone"):
        UTCDateTime().process_bind_param(datetime(2026, 12, 1), dialect())
