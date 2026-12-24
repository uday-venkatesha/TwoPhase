"""Serve aggregate evaluation data without requiring a demo session."""

from fastapi import APIRouter, Request

from relay.api.dependencies import service
from relay.api.public import summary
from relay.llm.types import JsonObject

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/summary")
async def report(request: Request) -> JsonObject:
    """Read the saved measured report; never run an evaluation in a request."""
    return summary(service(request).settings.project_dir)
