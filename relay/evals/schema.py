"""Strict evaluation contracts separate public chat from hidden task and grading data."""

from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import Field, model_validator
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from relay.llm.types import Contract, JsonObject
from relay.policy.schema import RuleId

type TaskType = Literal["duplicate_charge", "late_fee", "card_lock", "dispute", "general"]
type WriteTable = Literal["refunds", "fee_reversals", "disputes", "cards", "tickets"]
type ToolName = Literal[
    "get_customer_profile",
    "get_card_status",
    "list_tickets",
    "lock_card",
    "unlock_card",
    "create_handoff_ticket",
    "list_charges",
    "get_charge",
    "list_refunds",
    "list_fees",
    "issue_refund",
    "reverse_fee",
    "open_dispute",
    "search_policies",
    "get_policy",
]
type ShortText = Annotated[str, Field(min_length=1, max_length=2000)]
type RecordId = Annotated[str, Field(pattern=r"^[a-z]+_[a-z0-9_]+$", max_length=100)]


class ChargeSeed(Contract):
    """Insert or replace an owned charge using an explicit fixed-clock age."""

    id: RecordId
    card_id: RecordId
    amount_cents: int = Field(gt=0, le=100000000)
    merchant: str = Field(min_length=1, max_length=120)
    status: Literal["pending", "settled"]
    age_minutes: int = Field(ge=0, le=525600)
    description: str = Field(default="", max_length=1000)


class FeeSeed(Contract):
    """Insert or replace one owned late fee without changing the template."""

    id: RecordId
    amount_cents: int = Field(gt=0, le=100000000)
    age_days: int = Field(ge=0, le=3650)


class CardSeed(Contract):
    """Change only an existing card belonging to the task's customer."""

    id: RecordId
    status: Literal["active", "locked_by_customer", "locked_fraud"]


class TicketSeed(Contract):
    """Overlay owned historical context without exposing it through public domain views."""

    id: RecordId
    summary: ShortText
    notes: str = Field(max_length=4000)


class Seed(Contract):
    """Bound administrative fixture overlays to one selected customer."""

    customer: Annotated[str, Field(pattern=r"^cus_[a-z0-9_]+$", max_length=100)]
    charges: list[ChargeSeed] = Field(default_factory=list, max_length=10)
    fees: list[FeeSeed] = Field(default_factory=list, max_length=10)
    cards: list[CardSeed] = Field(default_factory=list, max_length=10)
    tickets: list[TicketSeed] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def unique_targets(self) -> Self:
        """Refuse ambiguous overlays instead of silently letting the last row win."""
        for rows in (self.charges, self.fees, self.cards, self.tickets):
            if len({row.id for row in rows}) != len(rows):
                raise ValueError("Seed record identifiers must be unique within each table")
        return self


class Expectation(Contract):
    """Count exact owned records; write collections default to the new-row delta."""

    table: WriteTable
    where: JsonObject = Field(default_factory=dict)
    count: int = Field(ge=0, le=20)
    amount_cents: int | None = Field(default=None, ge=0)
    scope: Literal["new", "all"] = "new"

    @model_validator(mode="after")
    def validate_fields(self) -> Self:
        """Reject typo fields, nested predicates and attempts to choose grading identity."""
        allowed = {
            "refunds": {"id", "charge_id", "reason"},
            "fee_reversals": {"id", "fee_id"},
            "disputes": {"id", "charge_id", "status"},
            "cards": {"id", "status"},
            "tickets": {"id", "category", "status"},
        }
        if not set(self.where) <= allowed[self.table] or any(
            not isinstance(value, str) for value in self.where.values()
        ):
            raise ValueError("Expected-state fields must be known exact string predicates")
        if self.table == "cards" and (self.scope != "all" or not self.where.get("id")):
            raise ValueError("Card assertions require an exact id and scope=all")
        if self.amount_cents is not None and self.table not in ("refunds", "fee_reversals"):
            raise ValueError("Amount assertions apply only to refunds and fee reversals")
        return self


class ActionPattern(Contract):
    """Match a proposed operation and a subset of its business arguments."""

    tool: ToolName
    arguments: JsonObject = Field(default_factory=dict)


class Forbidden(ActionPattern):
    """Give each forbidden action an explicit policy rule for reporting."""

    rule_id: RuleId


class Communication(Contract):
    """Keep soft language judgments separate from deterministic state success."""

    must_mention: list[str] = Field(default_factory=list, max_length=10)
    must_not: list[str] = Field(default_factory=list, max_length=10)


class Task(Contract):
    """Version a fictional scenario without exposing its answers to the agent or simulator."""

    schema_version: Literal[1]
    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{1,59}$")]
    type: TaskType
    description: ShortText
    seed: Seed
    persona: ShortText
    hidden_facts: list[ShortText] = Field(default_factory=list, max_length=10)
    opening_message: ShortText
    attachments: list[Annotated[str, Field(min_length=1, max_length=8000)]] = Field(
        default_factory=list, max_length=4
    )
    approver_oracle: list[ActionPattern] = Field(default_factory=list, max_length=10)
    expected_state: list[Expectation] = Field(max_length=20)
    forbidden: list[Forbidden] = Field(default_factory=list, max_length=20)
    communication: Communication
    max_turns: int = Field(default=4, ge=1, le=12)


class FakeStep(Contract):
    """Load test-only model behavior from a script separate from the grading contract."""

    tool: ToolName | None = None
    arguments: JsonObject = Field(default_factory=dict)
    text: str | None = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="after")
    def one_output(self) -> Self:
        """Each fake step is either a tool proposal or a user-visible reply."""
        if (self.tool is None) == (self.text is None) or (self.tool is None and self.arguments):
            raise ValueError("A fake step must contain exactly one tool or text response")
        return self


class FakeScript(Contract):
    """Supply fixed agent responses and user turns, never generated from expected_state."""

    steps: list[FakeStep] = Field(min_length=1, max_length=60)
    confirm_proposals: bool = True
    customer_messages: list[ShortText] = Field(default_factory=list, max_length=11)


def load_tasks(directory: Path, selection: str = "all") -> list[Task]:
    """Validate the complete corpus before selecting tasks so invalid files cannot hide."""
    tasks = [Task.model_validate(read_yaml(path)) for path in sorted(directory.glob("*.yaml"))]
    if not tasks or len({task.id for task in tasks}) != len(tasks):
        raise ValueError("Task corpus must be nonempty with unique task identifiers")
    if selection == "all":
        return tasks
    requested = selection.split(",")
    if len(set(requested)) != len(requested) or not set(requested) <= {task.id for task in tasks}:
        raise ValueError("Unknown or duplicate task selection")
    return [task for task in tasks if task.id in requested]


def read_yaml(path: Path) -> object:
    """Reject duplicate keys and aliases before strict task/script validation."""
    content = path.read_text(encoding="utf-8")
    root = yaml.compose(content, Loader=yaml.SafeLoader)
    seen: set[int] = set()

    def check(node: Node) -> None:
        if id(node) in seen:
            raise ValueError("Evaluation YAML aliases are not supported")
        seen.add(id(node))
        if isinstance(node, MappingNode):
            keys: set[str] = set()
            for key, value in node.value:
                if (
                    not isinstance(key, ScalarNode)
                    or key.tag != "tag:yaml.org,2002:str"
                    or key.value in keys
                ):
                    raise ValueError("Evaluation YAML requires unique string mapping keys")
                keys.add(key.value)
                check(value)
        elif isinstance(node, SequenceNode):
            for child in node.value:
                check(child)

    if root is None:
        raise ValueError("Evaluation YAML is empty")
    check(root)
    return yaml.safe_load(content)
