"""Replay committed per-run events through SSE without tying execution to a connection."""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator

from fastapi import Request
from starlette.responses import StreamingResponse

from relay.api.auth import Principal, current_identity
from relay.api.errors import APIError
from relay.api.repository import TERMINAL, GatewayRepository
from relay.api.service import GatewayService


async def event_response(
    request: Request, svc: GatewayService, actor: Principal, run_id: str
) -> StreamingResponse:
    """Authorize and validate the replay cursor before committing HTTP response headers."""
    run = await svc.run(actor, run_id)
    last = request.headers.get("last-event-id")
    cursor = 0
    if last is not None:
        match = re.fullmatch(re.escape(run_id) + r":([0-9]{1,16})", last)
        if match is None or len(request.headers.getlist("last-event-id")) != 1:
            raise APIError(400, "invalid_cursor", "Last-Event-ID must belong to this run")
        cursor = int(match[1])
        if cursor > run.event_sequence:
            raise APIError(400, "invalid_cursor", "Last-Event-ID is ahead of this run")

    async def stream() -> AsyncIterator[str]:
        nonlocal cursor
        last_check, heartbeat = 0.0, time.monotonic()
        try:
            while not await request.is_disconnected():
                now = time.monotonic()
                if now - last_check >= 1:
                    await current_identity(svc.factory, actor)
                    last_check = now
                async with svc.factory() as session:
                    row, events = await GatewayRepository(session, actor).events(run_id, cursor)
                for event in events:
                    cursor = event.sequence
                    yield f"id: {run_id}:{cursor}\nevent: {event.kind}\ndata: {json.dumps(event.payload, ensure_ascii=False)}\n\n"
                if row.status in (*TERMINAL, "failed") and cursor >= row.event_sequence:
                    return
                if now - heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    heartbeat = now
                await asyncio.sleep(svc.settings.api_poll_seconds)
        except asyncio.CancelledError:
            raise
        except Exception:
            # HTTP status is already sent. Reconnect performs authentication and replay again.
            yield 'event: stream.error\ndata: {"code":"reconnect_required"}\n\n'

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
        },
    )
