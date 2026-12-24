"""Keep operational views scoped to a separately provisioned administrator."""

from fastapi import APIRouter, Request

from relay.api.dependencies import Actor, service
from relay.llm.types import JsonObject

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/metrics")
async def metrics(request: Request, actor: Actor) -> JsonObject:
    """Return this administrator's sandbox counts; demo bootstrap never mints admin tokens."""
    return await service(request).metrics(actor)
