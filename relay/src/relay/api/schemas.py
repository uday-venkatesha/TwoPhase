"""Strict HTTP contracts expose customer state without private inputs or authorization evidence."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, field_validator

from relay.db.models import AgentThread, ApprovalRequest, Message, Run
from relay.llm.types import Contract, JsonObject

Text = Annotated[str, Field(min_length=1, max_length=2000)]
Attachment = Annotated[str, Field(min_length=1, max_length=8000)]


class EmptyInput(Contract):
    """Refuse identity or policy configuration supplied in resource-creation bodies."""


class MessageInput(Contract):
    """Accept bounded text attachments only; binary file parsing is not implemented."""

    text: Text
    attachments: list[Attachment] = Field(default_factory=list, max_length=4)

    @field_validator("text")
    @classmethod
    def content(cls, value: str) -> str:
        """Reject empty messages and values Postgres text cannot store."""
        if not value.strip() or "\x00" in value:
            raise ValueError("Message must contain visible text without null bytes")
        return value

    @field_validator("attachments")
    @classmethod
    def documents(cls, values: list[str]) -> list[str]:
        """Keep private attachment values valid for durable JSON storage."""
        if any("\x00" in value for value in values):
            raise ValueError("Attachments cannot contain null bytes")
        return values


class ConfirmationInput(Contract):
    """Represent an exact button action, not consent extracted from conversation."""

    accepted: bool


class ApprovalInput(Contract):
    """Bind a review decision to a recorded request and a bounded reviewer note."""

    approved: bool
    note: Text

    @field_validator("note")
    @classmethod
    def valid_note(cls, value: str) -> str:
        """Require a meaningful note for either decision."""
        return MessageInput.content(value)


class ThreadView(Contract):
    """Expose an owned conversation handle."""

    id: str
    created_at: datetime

    @classmethod
    def from_row(cls, row: AgentThread) -> "ThreadView":
        """Select public fields explicitly instead of serializing an ORM object."""
        return cls(id=row.id, created_at=row.created_at)


class MessageView(Contract):
    """Keep intake attachments and replay fingerprints out of chat history."""

    id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime

    @classmethod
    def from_row(cls, row: Message) -> "MessageView":
        """Return only the saved visible message."""
        return cls.model_validate(
            {"id": row.id, "role": row.role, "content": row.content, "created_at": row.created_at}
        )


class RunView(Contract):
    """Expose state and exact pending-control identifiers, never raw graph checkpoints."""

    id: str
    thread_id: str
    status: str
    output: str
    waiting_id: str | None
    waiting_kind: str | None
    error_code: str | None
    last_event_id: str | None

    @classmethod
    def from_row(cls, row: Run) -> "RunView":
        """Derive the last event handle from the committed per-run sequence."""
        return cls(
            id=row.id,
            thread_id=row.thread_id,
            status=row.status,
            output=row.output,
            waiting_id=row.waiting_id,
            waiting_kind=row.waiting_kind,
            error_code=row.error_code,
            last_event_id=f"{row.id}:{row.event_sequence}" if row.event_sequence else None,
        )


class ApprovalView(Contract):
    """Show reviewers the recorded proposal without returning internal policy snapshots."""

    id: str
    thread_id: str
    run_id: str
    status: str
    required_role: str
    amount_cents: int | None
    reasons: list[str]
    tool: str
    arguments: JsonObject

    @classmethod
    def from_row(cls, row: ApprovalRequest) -> "ApprovalView":
        """Use the immutable proposal stored before the graph interrupted."""
        return cls.model_validate(
            {
                "id": row.id,
                "thread_id": row.thread_id,
                "run_id": row.run_id,
                "status": row.status,
                "required_role": row.required_role,
                "amount_cents": row.amount_cents,
                "reasons": row.reasons,
                "tool": row.action["tool"],
                "arguments": row.action["arguments"],
            }
        )


class ErrorDetail(Contract):
    """Document the shared error fields in OpenAPI."""

    code: str
    message: str
    request_id: str


class ErrorView(Contract):
    """Wrap all application errors in one stable envelope."""

    error: ErrorDetail
