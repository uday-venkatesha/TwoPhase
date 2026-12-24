"""Expose role-checked human review without introducing claims or leases yet."""

from fastapi import APIRouter, Request

from relay.api.dependencies import Actor, runtime, service
from relay.api.schemas import ApprovalInput, ApprovalView
from relay.llm.types import JsonObject

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("")
async def listing(request: Request, actor: Actor) -> list[ApprovalView]:
    """List pending requests this role can decide in its sandbox."""
    return [ApprovalView.from_row(row) for row in await service(request).approvals(actor)]


@router.get("/{approval_id}")
async def detail(request: Request, actor: Actor, approval_id: str) -> ApprovalView:
    """Show the recorded proposal to an authorized reviewer."""
    return ApprovalView.from_row(await service(request).approval(actor, approval_id))


@router.post("/{approval_id}/decision", status_code=202)
async def decide(
    request: Request, actor: Actor, approval_id: str, body: ApprovalInput
) -> JsonObject:
    """Commit the human decision before scheduling the customer's paused run."""
    run_id = await service(request).decide(actor, approval_id, body.approved, body.note)
    runtime(request).schedule(actor.sandbox_id, run_id)
    return {"run_id": run_id}
