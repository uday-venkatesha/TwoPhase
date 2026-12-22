"""Check bounded graph execution using real LangGraph scheduling and a memory checkpointer."""

from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from relay.agent.graph import build_graph
from relay.agent.state import AgentState
from relay.domain.types import CustomerScope
from relay.llm.client import ManagedLLM, tool_reply
from relay.llm.config import load_configuration
from relay.llm.types import Usage
from relay.observability.tracing import Tracer

PROJECT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "budget,expected_tools",
    [("max_tool_calls", 1), ("max_model_calls", 1), ("max_cost_nano_usd", 0)],
)
async def test_limit_stops_loop_without_dispatching_excess_proposals(budget, expected_tools):
    """An endlessly proposing model cannot exceed tool/model limits or spend after a reported overrun."""
    models, rates = load_configuration(PROJECT)
    limits = models.run.model_copy(update={budget: 1})
    calls = []

    class RepeatingBackend:
        async def generate(self, request):
            reply = tool_reply("list_charges", {}, f"call_{request.sequence}")
            reply.usage = Usage(input_tokens=10, output_tokens=5)
            return reply

    class Tools:
        definitions = []

        async def call(self, call, scope, retry_key):
            calls.append(retry_key)
            return {"charges": []}

    async def no_wait(seconds):
        pass

    scope = CustomerScope(sandbox_id="sbx_limit", customer_id="cus_alice", actor_id="usr_alice")
    graph = build_graph(
        llm=ManagedLLM(RepeatingBackend(), models.agent, rates, sleep=no_wait),
        tools=Tools(),
        scope=scope,
        limits=limits,
        tracer=Tracer(),
        instructions="test",
        checkpointer=InMemorySaver(),
    )
    result = AgentState.model_validate(
        await graph.ainvoke(
            AgentState(
                thread_id="thr_limit",
                run_id="run_limit",
                started_at="2026-12-21T00:00:00+00:00",
                **scope.model_dump(),
            ),
            {"configurable": {"thread_id": "thr_limit"}},
        )
    )
    assert result.status == "limited" and result.pending == []
    assert len(calls) == expected_tools
    assert result.cost_nano_usd > 0
