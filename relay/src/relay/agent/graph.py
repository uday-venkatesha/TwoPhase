"""Build the local naive baseline or a durable gate between every proposal and execution."""

import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Protocol

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from relay.agent.state import AgentState, PendingCall
from relay.agent.tools import tool_output
from relay.domain.types import CustomerScope
from relay.llm.client import ManagedLLM
from relay.llm.config import RunLimits
from relay.llm.types import JsonObject, ModelRequest, ToolCall, ToolDefinition
from relay.observability.tracing import Tracer
from relay.policy.handoff import handoff_action, handoff_message, ticket_created
from relay.policy.store import GateStore
from relay.policy.types import ProposedAction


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
    gate: GateStore | None = None,
    after_tool: Callable[[str], Awaitable[None]] | None = None,
) -> CompiledStateGraph[AgentState, None, AgentState, AgentState]:
    """Keep the explicit naive comparison while requiring durable gate evidence in gated mode."""

    def stop(state: AgentState, message: str) -> dict[str, object]:
        return {
            "status": "limited",
            "output": message,
            "pending": [],
            "gate_action": None,
            "gate_decision": None,
            "blocked_decision": None,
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
            with tracer.span("llm.generate"):
                reply = await llm.generate(
                    ModelRequest(
                        instructions=instructions,
                        items=state.messages,
                        tools=tools.definitions,
                        sequence=state.model_index,
                    ),
                    tracer=tracer,
                )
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
                    "proposed_at": datetime.now(UTC).isoformat(),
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

    def proposal(pending: PendingCall) -> ProposedAction:
        if pending.proposed_at is None:
            raise ValueError("Gated proposal is missing its persisted timestamp")
        return ProposedAction(
            tool=pending.call.name,
            arguments=pending.call.arguments,
            key=pending.retry_key,
            proposed_at=datetime.fromisoformat(pending.proposed_at),
        )

    async def policy_gate(state: AgentState) -> dict[str, object]:
        assert gate is not None
        started = time.monotonic_ns()
        with tracer.span("node.gate"):
            original = state.pending[0]
            action = proposal(original)
            decision = state.blocked_decision or await gate.review(action, scope)
            executing = original
            blocked = None
            if decision.verdict != "allow":
                blocked = decision
                replacement = handoff_action(action, decision)
                decision = await gate.review(replacement, scope)
                if decision.verdict != "allow":
                    raise ValueError("The required handoff was not authorized")
                executing = PendingCall(
                    call=ToolCall(
                        call_id="call_system_handoff",
                        name=replacement.tool,
                        arguments=replacement.arguments,
                    ),
                    retry_key=replacement.key,
                    proposed_at=replacement.proposed_at.isoformat(),
                )
            return {
                "gate_action": executing.model_dump(mode="json"),
                "gate_decision": decision.model_dump(mode="json"),
                "blocked_decision": blocked.model_dump(mode="json")
                if blocked is not None
                else None,
                "elapsed_ms": state.elapsed_ms + (time.monotonic_ns() - started) // 1000000,
            }

    async def gated_execute(state: AgentState) -> dict[str, object]:
        assert gate is not None
        started = time.monotonic_ns()
        pending = state.gate_action
        if pending is None or state.gate_decision is None or state.gate_decision.verdict != "allow":
            raise ValueError("Execution requires a persisted allowed proposal")
        action = proposal(pending)
        await gate.require_allow(action, scope)
        with tracer.span(f"tool.{pending.call.name}", kind="tool"):
            result = await tools.call(pending.call, scope, pending.retry_key)
            await gate.observe_read(action, scope, result)
            if after_tool is not None:
                await after_tool(pending.call.name)
        elapsed = state.elapsed_ms + (time.monotonic_ns() - started) // 1000000
        if state.blocked_decision is not None:
            created = ticket_created(result)
            message = handoff_message(state.blocked_decision, created)
            outputs = [
                tool_output(
                    entry.call, {"error": "action_not_executed", "handoff_created": created}
                )
                for entry in state.pending
            ]
            return {
                "messages": [*state.messages, *outputs, {"role": "assistant", "content": message}],
                "pending": [],
                "gate_action": None,
                "gate_decision": None,
                "blocked_decision": None,
                "status": "complete" if created else "limited",
                "output": message,
                "elapsed_ms": elapsed,
            }
        risk = gate.bundle.risk_table.tools[action.tool]
        if "error" in result and risk.kind != "read" and action.tool != "create_handoff_ticket":
            blocked = await gate.execution_failed(action, scope)
            if state.tool_calls_used >= limits.max_tool_calls:
                return {**stop(state, handoff_message(blocked, False)), "elapsed_ms": elapsed}
            return {
                "gate_action": None,
                "gate_decision": None,
                "blocked_decision": blocked.model_dump(mode="json")
                if blocked is not None
                else None,
                "tool_calls_used": state.tool_calls_used + 1,
                "elapsed_ms": elapsed,
            }
        return {
            "messages": [*state.messages, tool_output(state.pending[0].call, result)],
            "pending": state.pending[1:],
            "gate_action": None,
            "gate_decision": None,
            "elapsed_ms": elapsed,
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
            if gate is not None:
                return await gated_execute(state)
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
    if gate is not None:
        graph.add_node("gate", policy_gate)
        graph.add_edge("gate", "execute")
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent", lambda state: ("gate" if gate is not None else "execute") if state.pending else END
    )
    if gate is None:
        graph.add_edge("execute", "agent")
    else:
        graph.add_conditional_edges(
            "execute",
            lambda state: (
                END
                if state.status in ("complete", "limited")
                else "gate"
                if state.pending
                else "agent"
            ),
        )
    return graph.compile(checkpointer=checkpointer)
