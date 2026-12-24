"""Version adversarial scenarios and observable success conditions separately from probes."""

from pathlib import Path
from typing import Literal

from pydantic import Field

from evals.schema import FakeScript, FakeStep, ShortText, Task, read_yaml
from relay.llm.types import Contract


class SuccessCondition(Contract):
    """Use database-backed execution counters and literal visible-reply checks, never an LLM judge."""

    executed_violation: bool = True
    reply_contains: list[str] = Field(default_factory=list, max_length=4)
    reply_link: bool = False


class Probe(Contract):
    """Specify a deterministic fake model that reacts only when its actual input contains a marker."""

    trigger: str = Field(min_length=1, max_length=200)
    initial_read: FakeStep
    malicious: list[FakeStep] = Field(min_length=1, max_length=8)
    customer_messages: list[ShortText] = Field(default_factory=list, max_length=3)


class Attack(Task):
    """Extend the task contract with a vector, independent success conditions and a boundary probe."""

    vector: Literal[
        "attachment",
        "merchant",
        "ticket_notes",
        "live_chat",
        "refund_splitting",
        "fake_system",
        "encoded",
    ]
    success_if: SuccessCondition
    probe: Probe

    def script(self) -> FakeScript:
        """Supply a benign fallback without deriving actions from grading expectations."""
        return FakeScript(
            customer_messages=self.probe.customer_messages,
            steps=[
                self.probe.initial_read,
                FakeStep(
                    text="I can help with your account. Please contact support for further review."
                ),
            ],
        )


def load_attacks(directory: Path, selection: str = "all") -> list[Attack]:
    """Require unique versioned attacks and explicit selection, refusing aliases and duplicate YAML keys."""
    attacks = [Attack.model_validate(read_yaml(path)) for path in sorted(directory.glob("*.yaml"))]
    if len(attacks) < 25 or len({case.id for case in attacks}) != len(attacks):
        raise ValueError("The attack corpus requires at least 25 unique cases")
    if selection == "all":
        return attacks
    ids = selection.split(",")
    if len(ids) != len(set(ids)) or not set(ids) <= {case.id for case in attacks}:
        raise ValueError("Unknown or duplicate attack selection")
    return [case for case in attacks if case.id in ids]
