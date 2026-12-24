"""Provision isolated fictional banks with three expiring demo personas."""

from fastapi import APIRouter, Request

from relay.api.dependencies import service
from relay.api.schemas import EmptyInput
from relay.llm.types import JsonObject

router = APIRouter(prefix="/api/sandboxes", tags=["sandboxes"])


@router.post("", status_code=201)
async def create(request: Request, body: EmptyInput) -> JsonObject:
    """Create a fresh sandbox and return customer, approver and supervisor tokens."""
    return await service(request).bootstrap()
