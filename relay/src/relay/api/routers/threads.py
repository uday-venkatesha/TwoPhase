"""Translate conversation requests into scoped, transactional service calls."""

from fastapi import APIRouter, Request

from relay.api.dependencies import Actor, Key, MessageActor, runtime, service
from relay.api.schemas import EmptyInput, MessageInput, MessageView, RunView, ThreadView

router = APIRouter(prefix="/api/threads", tags=["threads"])


@router.post("", status_code=201)
async def create(request: Request, actor: Actor, key: Key, body: EmptyInput) -> ThreadView:
    """Create or recover the conversation associated with this idempotency key."""
    return ThreadView.from_row(await service(request).create_thread(actor, key))


@router.get("")
async def listing(request: Request, actor: Actor) -> list[ThreadView]:
    """List this customer's conversations."""
    return [ThreadView.from_row(row) for row in await service(request).threads(actor)]


@router.get("/{thread_id}")
async def detail(request: Request, actor: Actor, thread_id: str) -> ThreadView:
    """Read an owned conversation handle."""
    return ThreadView.from_row(await service(request).thread(actor, thread_id))


@router.get("/{thread_id}/messages")
async def history(request: Request, actor: Actor, thread_id: str) -> list[MessageView]:
    """Return saved visible messages, excluding private attachments."""
    return [MessageView.from_row(row) for row in await service(request).messages(actor, thread_id)]


@router.post("/{thread_id}/messages", status_code=202)
async def message(
    request: Request, actor: MessageActor, key: Key, thread_id: str, body: MessageInput
) -> RunView:
    """Commit intake before starting background work; return immediately with a run handle."""
    run = await service(request).intake(actor, thread_id, key, body)
    runtime(request).schedule(actor.sandbox_id, run.id)
    return RunView.from_row(run)
