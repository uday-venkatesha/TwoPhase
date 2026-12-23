"""Pause without side effects; resumption reruns each node and returns to fresh policy review."""

from langgraph.types import interrupt

from relay.agent.state import AgentState


def confirm(state: AgentState) -> dict[str, object]:
    """Expose only the exact confirmation control; its return value is never authorization."""
    interrupt({"kind": "confirmation", "request_id": state.waiting_id, "message": state.output})
    return {"status": "running", "waiting_id": None, "waiting_kind": None, "output": ""}


def approval(state: AgentState) -> dict[str, object]:
    """Release the worker until a committed reviewer decision supplies a durable wake-up."""
    interrupt({"kind": "approval", "request_id": state.waiting_id, "message": state.output})
    return {"status": "running", "waiting_id": None, "waiting_kind": None, "output": ""}
