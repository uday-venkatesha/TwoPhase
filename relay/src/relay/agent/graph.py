"""The isolated Phase 4 naive baseline: model proposals followed by private tool execution."""

import time
from collections.abc import Awaitable, Callable
from typing import Protocol

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from relay.agent.state import AgentState
from relay.agent.tools import tool_output
from relay.domain.types import CustomerScope
from relay.llm.client import ManagedLLM
from relay.llm.config import RunLimits
from relay.llm.types import JsonObject, ModelRequest, ToolCall, ToolDefinition
from relay.observability.tracing import Tracer


class Tools(Protocol):
    """Accept the authenticated MCP catalog or a deliberate test double."""

    definitions: list[ToolDefinition]

    async def call(self, call: ToolCall, scope: CustomerScope, retry_key: str) -> JsonObject:
        """Execute with caller-owned context, never identity suggested by the model."""
        ...


def build_graph(
    *,
    llm: ManagedLLM,
    tools: Tools,
    scope: CustomerScope,
    limits: RunLimits,
    tracer: Tracer,
    instructions: str,
    checkpointer: BaseCheckpointSaver[str],
    after_tool: Callable[[str], Awaitable[None]] | None = None,
) -> CompiledStateGraph[AgentState, None, AgentState, AgentState]:
    """Build only agent/execute nodes; policy authorization is intentionally absent in this baseline."""

    def stop(state: AgentState, message: str) -> dict[str, object]:
        return {
            "status": "limited",
            "output": message,
            "pending": [],
            "messages": [*state.messages, {"role": "assistant", "content": message}],
        }

    async def agent(state: AgentState) -> dict[str, object]:
        started = time.monotonic_ns()
        with tracer.span("node.agent"):
            if state.model_calls_used >= limits.max_model_calls:
                return stop(state, "The model-call limit was reached. No further actions were run.")
            if state.cost_nano_usd >= limits.max_cost_nano_usd:
                return stop(
                    state, "The run's model budget was reached. No further actions were run."
                )
            with tracer.span("llm.generate", kind="generation", model=llm.config.model) as span:
                reply = await llm.generate(
                    ModelRequest(
                        instructions=instructions,
                        items=state.messages,
                        tools=tools.definitions,
                        sequence=state.model_index,
                    )
                )
                span.usage, span.cost_nano_usd = reply.usage, reply.cost_nano_usd
            usage: dict[str, object] = {
                "elapsed_ms": state.elapsed_ms + (time.monotonic_ns() - started) // 1000000,
                "model_index": state.model_index + 1,
                "model_calls_used": state.model_calls_used + 1,
                "cost_nano_usd": state.cost_nano_usd + reply.cost_nano_usd,
                "input_tokens": state.input_tokens + reply.usage.input_tokens,
                "output_tokens": state.output_tokens + reply.usage.output_tokens,
            }
            if state.cost_nano_usd + reply.cost_nano_usd > limits.max_cost_nano_usd:
                return {
                    **stop(
                        state,
                        "The run's model budget was exceeded. No proposed tools were executed.",
                    ),
                    **usage,
                }
            if state.tool_calls_used + len(reply.calls) > limits.max_tool_calls:
                return {
                    **stop(state, "The tool-call limit was reached. No further actions were run."),
                    **usage,
                }
            pending = [
                {
                    "call": call.model_dump(),
                    "retry_key": f"{state.thread_id}:{state.run_id}:{state.model_index}:{index}",
                }
                for index, call in enumerate(reply.calls)
            ]
            return {
                **usage,
                "messages": [*state.messages, *reply.items],
                "pending": pending,
                "tool_calls_used": state.tool_calls_used + len(pending),
                "output": reply.text if not pending else "",
                "status": "running" if pending else "complete",
            }

    async def execute(state: AgentState) -> dict[str, object]:
        started = time.monotonic_ns()
        if (state.sandbox_id, state.customer_id, state.actor_id) != (
            scope.sandbox_id,
            scope.customer_id,
            scope.actor_id,
        ):
            raise ValueError("Checkpoint identity does not match the thread owner")
        with tracer.span("node.execute"):
            items: list[JsonObject] = []
            for pending in state.pending:
                with tracer.span(f"tool.{pending.call.name}", kind="tool"):
                    result = await tools.call(pending.call, scope, pending.retry_key)
                    if after_tool is not None:
                        await after_tool(pending.call.name)
                    items.append(tool_output(pending.call, result))
            return {
                "messages": [*state.messages, *items],
                "pending": [],
                "elapsed_ms": state.elapsed_ms + (time.monotonic_ns() - started) // 1000000,
            }

    graph = StateGraph(AgentState)
    graph.add_node("agent", agent)
    graph.add_node("execute", execute)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", lambda state: "execute" if state.pending else END)
    graph.add_edge("execute", "agent")
    return graph.compile(checkpointer=checkpointer)
