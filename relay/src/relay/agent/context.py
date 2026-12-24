"""Read private historical context through owned records while preserving public domain views."""

from copy import deepcopy

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.db.domain_repository import DomainRepository
from relay.db.models import Ticket
from relay.domain.types import CustomerScope
from relay.llm.types import JsonObject


async def ticket_context(
    factory: async_sessionmaker[AsyncSession], scope: CustomerScope, result: JsonObject
) -> JsonObject:
    """Supply the same private notes to reader-off/on agents without widening the public tool."""
    payload = deepcopy(result)
    rows = payload.get("tickets")
    if not isinstance(rows, list):
        return payload
    async with factory() as session:
        await DomainRepository(session, scope).identity()
        for item in rows:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            row = await session.get(Ticket, (scope.sandbox_id, item["id"]))
            if row is not None and row.customer_id == scope.customer_id:
                item["notes"] = row.notes
    return payload
