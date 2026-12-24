"""Read and resume owned runs, stream events and record customer confirmations."""

from fastapi import APIRouter, Request
from starlette.responses import StreamingResponse

from relay.api.dependencies import Actor, MessageActor, runtime, service
from relay.api.events import event_response
from relay.api.schemas import ConfirmationInput, EmptyInput, RunView
from relay.llm.types import JsonObject

router = APIRouter(prefix="/api", tags=["runs"])


@router.get("/runs/{run_id}")
async def detail(request: Request, actor: Actor, run_id: str) -> RunView:
    """Read the last persisted run state."""
    return RunView.from_row(await service(request).run(actor, run_id))


@router.post("/runs/{run_id}/resume", status_code=202)
async def resume(request: Request, actor: MessageActor, run_id: str, body: EmptyInput) -> RunView:
    """Resume a saved run after interruption; pending controls still require recorded decisions."""
    row = await service(request).resume(actor, run_id)
    runtime(request).schedule(actor.sandbox_id, run_id)
    return RunView.from_row(row)


@router.get(
    "/runs/{run_id}/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def events(request: Request, actor: Actor, run_id: str) -> StreamingResponse:
    """Replay committed SSE events after the optional Last-Event-ID header."""
    return await event_response(request, service(request), actor, run_id)


@router.get("/confirmations/{confirmation_id}")
async def confirmation(request: Request, actor: Actor, confirmation_id: str) -> JsonObject:
    """Display the recorded amount and target before a customer's button decision."""
    return await service(request).confirmation(actor, confirmation_id)


@router.post("/confirmations/{confirmation_id}", status_code=202)
async def confirm(
    request: Request, actor: Actor, confirmation_id: str, body: ConfirmationInput
) -> JsonObject:
    """Record consent or refusal atomically with its wake-up and stream event."""
    run_id = await service(request).confirm(actor, confirmation_id, body.accepted)
    runtime(request).schedule(actor.sandbox_id, run_id)
    return {"run_id": run_id}
