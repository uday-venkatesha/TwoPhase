"""Verify local Langfuse authentication, ingestion and readback without a paid model call."""

import asyncio
import json
import sys
import time
from uuid import uuid4

from langfuse import Langfuse

from relay.config import Settings
from relay.llm.client import FakeLLM, ManagedLLM, text_reply
from relay.llm.config import load_configuration
from relay.llm.types import ModelRequest
from relay.observability.logging import configure_logging
from relay.observability.tracing import create_tracer


async def check() -> None:
    """Export explicitly synthetic spans and require them to be readable from the real server."""
    settings = Settings()
    configure_logging(settings, stream=sys.stderr)
    tracer = create_tracer(settings)
    if tracer.client is None:
        raise ValueError("Load .env.observability before checking the local tracing stack")
    client = tracer.client
    run_id = f"run_smoke_{uuid4().hex}"
    trace_id = Langfuse.create_trace_id(seed=run_id)
    models, rates = load_configuration(settings.project_dir)
    try:
        if not await asyncio.to_thread(client.auth_check):
            raise RuntimeError("Langfuse authentication failed")
        with tracer.run(thread_id="thr_smoke", run_id=run_id, sandbox_id="sbx_smoke"):
            with tracer.span("node.agent"):
                await ManagedLLM(
                    FakeLLM([text_reply("Synthetic tracing check")]), models.agent, rates
                ).generate(
                    ModelRequest(instructions="Tracing check", items=[], tools=[], sequence=0),
                    tracer=tracer,
                )
            with tracer.span("node.execute"), tracer.span("tool.smoke_noop", kind="tool"):
                pass
        await tracer.flush()
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            response = await asyncio.to_thread(
                client.api.observations.get_many,
                trace_id=trace_id,
                limit=100,
                fields="basic,usage,model,metadata,io",
                expand_metadata="thread_id,run_id,sandbox_id",
            )
            rows = {row.name: row for row in response.data}
            if len(rows) == 5:
                generation = rows["llm.attempt"]
                assert generation.parent_observation_id == rows["node.agent"].id
                assert rows["node.agent"].parent_observation_id == rows["agent.run"].id
                assert generation.model == "FakeLLM" and generation.total_cost == 0
                assert all(row.input is None and row.output is None for row in response.data)
                sys.stdout.write(
                    json.dumps(
                        {
                            "status": "ok",
                            "trace_id": trace_id,
                            "observations": len(rows),
                            "model": "FakeLLM",
                            "provider_cost_usd": "0",
                        }
                    )
                    + "\n"
                )
                return
            await asyncio.sleep(2)
        raise RuntimeError("Langfuse did not expose all five observations before the deadline")
    finally:
        await tracer.close()


if __name__ == "__main__":
    asyncio.run(check())
