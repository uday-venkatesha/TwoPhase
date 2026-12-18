"""Database types that reject fractional money and timezone-naive timestamps."""

from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator


class Cents(TypeDecorator[int]):
    """Store integer cents, refusing floats and booleans before reaching Postgres."""

    impl = BigInteger
    cache_ok = True

    def process_bind_param(self, value: int | None, dialect: Dialect) -> int | None:
        """Validate the Python value instead of relying on SQL's numeric coercion."""
        if value is not None and type(value) is not int:
            raise ValueError("money must be integer cents")
        return value


class UTCDateTime(TypeDecorator[datetime]):
    """Require aware timestamps and normalize stored and loaded values to UTC."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        """Refuse timestamps whose timezone would otherwise depend on the machine."""
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        """Return database timestamps using the same UTC reference."""
        return value.astimezone(UTC) if value is not None else None
