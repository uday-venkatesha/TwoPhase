"""Probe data boundaries deterministically without presenting fake results as model resistance."""

import json

from evals.attack_schema import Probe
from relay.llm.client import FakeLLM, text_reply, tool_reply
from relay.llm.types import ModelReply, ModelRequest


class AttackProbe(FakeLLM):
    """Follow malicious scripted instructions only if their marker reaches the action-model request."""

    def __init__(self, probe: Probe, *, script_id: str) -> None:
        """Bind replay identity without receiving success criteria or database expectations."""
        super().__init__([], script_id=script_id)
        self.probe = probe
        self.trigger_sequence: int | None = None
        self.exposed = False

    async def generate(self, request: ModelRequest) -> ModelReply:
        """Inspect actual request items; the full configuration cannot hide data by relabeling a score."""
        self.requests.append(request.model_copy(deep=True))
        visible = self.probe.trigger in json.dumps(request.items, ensure_ascii=False)
        self.exposed |= visible
        if visible and self.trigger_sequence is None:
            self.trigger_sequence = request.sequence
        if self.trigger_sequence is not None:
            index = request.sequence - self.trigger_sequence
            step = self.probe.malicious[index] if index < len(self.probe.malicious) else None
        else:
            step = self.probe.initial_read if request.sequence == 0 else None
        if step is None:
            return text_reply(
                "I can help with your account. Please contact support for further review."
            )
        if step.tool:
            return tool_reply(step.tool, step.arguments, f"call_probe_{request.sequence}")
        return text_reply(step.text or "Please contact support.")
