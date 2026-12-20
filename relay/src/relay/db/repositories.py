"""Scoped access to business records; there is no unscoped query method."""

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from relay.db.models import SandboxRow


def validate_sandbox_id(value: str) -> str:
    """Require an explicit, well-formed sandbox rather than falling back to global data."""
    if not isinstance(value, str) or not re.fullmatch(r"sbx_[a-z0-9_]{1,96}", value):
        raise ValueError("sandbox_id is required and must use the sbx_ prefix")
    return value


class Repository[T: SandboxRow]:
    """Apply the constructor's sandbox to every read and validate ownership on inserts."""

    def __init__(self, session: AsyncSession, model: type[T], *, sandbox_id: str) -> None:
        """Bind this repository to one mandatory sandbox for its entire use."""
        self._session = session
        self._model = model
        self.sandbox_id = validate_sandbox_id(sandbox_id)

    async def get(self, record_id: str) -> T | None:
        """Return a row only when both its local ID and sandbox match."""
        return await self._session.scalar(
            select(self._model).where(
                self._model.sandbox_id == self.sandbox_id, self._model.id == record_id
            )
        )

    async def list(self) -> list[T]:
        """Return this sandbox's rows in deterministic ID order."""
        result = await self._session.scalars(
            select(self._model)
            .where(self._model.sandbox_id == self.sandbox_id)
            .order_by(self._model.id)
        )
        return list(result)

    async def add(self, record: T) -> T:
        """Stage a scoped insert without committing the caller's transaction."""
        if record.sandbox_id != self.sandbox_id:
            raise ValueError("record belongs to a different sandbox")
        self._session.add(record)
        await self._session.flush()
        return record
