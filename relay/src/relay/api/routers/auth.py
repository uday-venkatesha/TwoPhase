"""Describe the current verified session without supporting caller-selected personas."""

from fastapi import APIRouter

from relay.api.dependencies import Actor
from relay.llm.types import JsonObject

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/me")
async def me(actor: Actor) -> JsonObject:
    """Return the verified role, scope and expiry of this bearer token."""
    return actor.model_dump(mode="json")
