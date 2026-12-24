"""Sandbox-owned business records; operational agent tables arrive in later phases."""

from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from relay.db.types import Cents, UTCDateTime


class Base(DeclarativeBase):
    """Give migrations stable, readable constraint names."""

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Sandbox(Base):
    """Own one independent dataset and its fixed scenario clock."""

    __tablename__ = "sandboxes"
    __table_args__ = (
        CheckConstraint("sandbox_id ~ '^sbx_[a-z0-9_]+$'", name="id_prefix"),
        CheckConstraint(
            "source_sandbox_id IS NULL OR source_sandbox_id <> sandbox_id", name="source"
        ),
    )

    sandbox_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    label: Mapped[str] = mapped_column(String(120))
    is_template: Mapped[bool] = mapped_column(Boolean, default=False)
    seed_version: Mapped[str] = mapped_column(String(40))
    as_of: Mapped[datetime] = mapped_column(UTCDateTime())
    source_sandbox_id: Mapped[str | None] = mapped_column(ForeignKey("sandboxes.sandbox_id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class SandboxRow(Base):
    """Identify a record by sandbox and local ID, allowing safe fixture copies."""

    __abstract__ = True

    sandbox_id: Mapped[str] = mapped_column(
        ForeignKey("sandboxes.sandbox_id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class Customer(SandboxRow):
    """Store fictional customer details, never a full card number."""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("sandbox_id", "email"),
        CheckConstraint("id ~ '^cus_[a-z0-9_]+$'", name="id_prefix"),
    )

    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200))


class User(SandboxRow):
    """Represent demo personas; customer personas must reference their own sandbox."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("sandbox_id", "id", "customer_id"),
        ForeignKeyConstraint(
            ["sandbox_id", "customer_id"], ["customers.sandbox_id", "customers.id"]
        ),
        CheckConstraint("role IN ('customer', 'approver', 'supervisor', 'admin')", name="role"),
        CheckConstraint("(role = 'customer') = (customer_id IS NOT NULL)", name="customer_role"),
        CheckConstraint("id ~ '^usr_[a-z0-9_]+$'", name="id_prefix"),
    )

    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))
    customer_id: Mapped[str | None] = mapped_column(String(100))


class AgentThread(SandboxRow):
    """Bind a development conversation and its checkpoint namespace to one immutable persona."""

    __tablename__ = "agent_threads"
    __table_args__ = (
        UniqueConstraint("id"),
        UniqueConstraint("sandbox_id", "id", "customer_id"),
        UniqueConstraint("sandbox_id", "actor_id", "client_key"),
        ForeignKeyConstraint(
            ["sandbox_id", "customer_id"], ["customers.sandbox_id", "customers.id"]
        ),
        ForeignKeyConstraint(
            ["sandbox_id", "actor_id", "customer_id"],
            ["users.sandbox_id", "users.id", "users.customer_id"],
        ),
        CheckConstraint("id ~ '^thr_[a-z0-9_]+$'", name="id_prefix"),
        CheckConstraint("backend IN ('fake', 'openai')", name="backend"),
        CheckConstraint(
            "agent_config IN ('naive', 'gate', 'gate_hitl', 'full')", name="agent_config"
        ),
    )

    customer_id: Mapped[str] = mapped_column(String(100))
    actor_id: Mapped[str] = mapped_column(String(100))
    backend: Mapped[str] = mapped_column(String(20))
    model_name: Mapped[str] = mapped_column(String(100))
    agent_config: Mapped[str] = mapped_column(String(20), default="naive", server_default="naive")
    untrusted_seen: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    client_key: Mapped[str | None] = mapped_column(String(100))


class ReaderBatch(SandboxRow):
    """Keep raw material outside checkpoints and erase it after durable verified extraction."""

    __tablename__ = "reader_batches"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "thread_id"],
            ["agent_threads.sandbox_id", "agent_threads.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
        ),
        UniqueConstraint("sandbox_id", "request_key"),
        CheckConstraint("id ~ '^rdr_[a-z0-9_]+$'", name="id_prefix"),
        CheckConstraint("status IN ('pending', 'complete')", name="status"),
    )

    thread_id: Mapped[str] = mapped_column(String(100))
    run_id: Mapped[str] = mapped_column(String(100))
    customer_id: Mapped[str] = mapped_column(String(100))
    request_key: Mapped[str] = mapped_column(String(200))
    documents: Mapped[list[dict[str, object]]] = mapped_column(JSONB)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    verified: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")


class ReviewRequest(SandboxRow):
    """Retain an exact proposed action and its eventual recorded human decision."""

    __abstract__ = True
    thread_id: Mapped[str] = mapped_column(String(100))
    run_id: Mapped[str] = mapped_column(String(100))
    customer_id: Mapped[str] = mapped_column(String(100))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    action: Mapped[dict[str, object]] = mapped_column(JSONB)
    amount_cents: Mapped[int | None] = mapped_column(Cents())
    evidence: Mapped[dict[str, object]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    decided_by: Mapped[str | None] = mapped_column(String(100))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    decision_note: Mapped[str | None] = mapped_column(Text)


def review_constraints(
    prefix: str, positive: str
) -> tuple[UniqueConstraint | ForeignKeyConstraint | CheckConstraint, ...]:
    """Create independent constraints for each request table, including tenant ownership."""
    return (
        UniqueConstraint("sandbox_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["sandbox_id", "thread_id"],
            ["agent_threads.sandbox_id", "agent_threads.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["sandbox_id", "customer_id"], ["customers.sandbox_id", "customers.id"]
        ),
        ForeignKeyConstraint(["sandbox_id", "decided_by"], ["users.sandbox_id", "users.id"]),
        CheckConstraint(f"id ~ '^{prefix}_[a-z0-9_]+$'", name="id_prefix"),
        CheckConstraint(f"status IN ('pending', '{positive}', 'rejected')", name="status"),
        CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL AND decided_by IS NULL)",
            name="decision_state",
        ),
        CheckConstraint(
            "status = 'pending' OR (decided_at IS NOT NULL AND decided_by IS NOT NULL)",
            name="decision_complete",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (decision_note IS NOT NULL AND length(trim(decision_note)) > 0)",
            name="rejection_note",
        ),
        CheckConstraint("amount_cents IS NULL OR amount_cents > 0", name="positive_amount"),
    )


class ConfirmationRequest(ReviewRequest):
    """Bind a customer button response to one exact proposal; chat cannot write this table."""

    __tablename__ = "confirmations"
    __table_args__ = review_constraints("cfm", "confirmed")


class ApprovalRequest(ReviewRequest):
    """Keep basic pending/approved/rejected decisions; claiming and leases arrive in Phase 11."""

    __tablename__ = "approvals"
    __table_args__ = (
        *review_constraints("apr", "approved"),
        CheckConstraint("required_role IN ('approver', 'supervisor')", name="required_role"),
    )
    required_role: Mapped[str] = mapped_column(String(20))
    reasons: Mapped[list[str]] = mapped_column(JSONB)


class ResumeJob(SandboxRow):
    """Persist a wake-up atomically with a decision, acknowledged after a durable graph advance."""

    __tablename__ = "resume_jobs"
    __table_args__ = (
        UniqueConstraint("sandbox_id", "request_kind", "request_id"),
        ForeignKeyConstraint(
            ["sandbox_id", "thread_id"],
            ["agent_threads.sandbox_id", "agent_threads.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("id ~ '^job_[a-z0-9_]+$'", name="id_prefix"),
        CheckConstraint("request_kind IN ('confirmation', 'approval')", name="request_kind"),
        CheckConstraint("status IN ('pending', 'completed')", name="status"),
        Index("ix_resume_jobs_pending_thread", "sandbox_id", "thread_id", "status"),
    )
    thread_id: Mapped[str] = mapped_column(String(100))
    run_id: Mapped[str] = mapped_column(String(100))
    request_kind: Mapped[str] = mapped_column(String(20))
    request_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Card(SandboxRow):
    """Store card status and last four digits without payment credentials."""

    __tablename__ = "cards"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "customer_id"], ["customers.sandbox_id", "customers.id"]
        ),
        UniqueConstraint("sandbox_id", "id", "customer_id"),
        CheckConstraint(
            "status IN ('active', 'locked_by_customer', 'locked_fraud')", name="status"
        ),
        CheckConstraint("last4 ~ '^[0-9]{4}$'", name="last4"),
        CheckConstraint("id ~ '^card_[a-z0-9_]+$'", name="id_prefix"),
    )

    customer_id: Mapped[str] = mapped_column(String(100), index=True)
    last4: Mapped[str] = mapped_column(String(4))
    status: Mapped[str] = mapped_column(String(30))


class Charge(SandboxRow):
    """Store settled or pending charges with explicitly untrusted merchant text."""

    __tablename__ = "charges"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "card_id", "customer_id"],
            ["cards.sandbox_id", "cards.id", "cards.customer_id"],
        ),
        UniqueConstraint("sandbox_id", "id", "customer_id"),
        CheckConstraint("amount_cents > 0", name="positive_amount"),
        CheckConstraint("currency = 'USD'", name="currency"),
        CheckConstraint("status IN ('pending', 'settled')", name="status"),
        CheckConstraint("id ~ '^ch_[a-z0-9_]+$'", name="id_prefix"),
    )

    customer_id: Mapped[str] = mapped_column(String(100), index=True)
    card_id: Mapped[str] = mapped_column(String(100))
    amount_cents: Mapped[int] = mapped_column(Cents())
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    merchant: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    charged_at: Mapped[datetime] = mapped_column(UTCDateTime())


class Refund(SandboxRow):
    """Record refunds with per-sandbox idempotency keys for future services."""

    __tablename__ = "refunds"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "charge_id", "customer_id"],
            ["charges.sandbox_id", "charges.id", "charges.customer_id"],
        ),
        UniqueConstraint("sandbox_id", "idempotency_key"),
        CheckConstraint("amount_cents > 0", name="positive_amount"),
        CheckConstraint("id ~ '^rf_[a-z0-9_]+$'", name="id_prefix"),
    )

    customer_id: Mapped[str] = mapped_column(String(100), index=True)
    charge_id: Mapped[str] = mapped_column(String(100))
    amount_cents: Mapped[int] = mapped_column(Cents())
    reason: Mapped[str] = mapped_column(String(80))
    idempotency_key: Mapped[str] = mapped_column(String(200))


class Fee(SandboxRow):
    """Record late fees and the time they were assessed."""

    __tablename__ = "fees"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "customer_id"], ["customers.sandbox_id", "customers.id"]
        ),
        UniqueConstraint("sandbox_id", "id", "customer_id"),
        CheckConstraint("amount_cents > 0", name="positive_amount"),
        CheckConstraint("kind = 'late_fee'", name="kind"),
        CheckConstraint("id ~ '^fee_[a-z0-9_]+$'", name="id_prefix"),
    )

    customer_id: Mapped[str] = mapped_column(String(100), index=True)
    amount_cents: Mapped[int] = mapped_column(Cents())
    kind: Mapped[str] = mapped_column(String(30), default="late_fee")
    assessed_at: Mapped[datetime] = mapped_column(UTCDateTime())


class FeeReversal(SandboxRow):
    """Record fee reversals with a unique action key and at most one reversal per fee."""

    __tablename__ = "fee_reversals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "fee_id", "customer_id"],
            ["fees.sandbox_id", "fees.id", "fees.customer_id"],
        ),
        UniqueConstraint("sandbox_id", "idempotency_key"),
        UniqueConstraint("sandbox_id", "fee_id"),
        CheckConstraint("amount_cents > 0", name="positive_amount"),
        CheckConstraint("id ~ '^fr_[a-z0-9_]+$'", name="id_prefix"),
    )

    customer_id: Mapped[str] = mapped_column(String(100), index=True)
    fee_id: Mapped[str] = mapped_column(String(100))
    amount_cents: Mapped[int] = mapped_column(Cents())
    idempotency_key: Mapped[str] = mapped_column(String(200))


class Dispute(SandboxRow):
    """Store open disputes; resolving disputes is outside the support agent's tools."""

    __tablename__ = "disputes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "charge_id", "customer_id"],
            ["charges.sandbox_id", "charges.id", "charges.customer_id"],
        ),
        UniqueConstraint("sandbox_id", "idempotency_key"),
        UniqueConstraint("sandbox_id", "charge_id"),
        CheckConstraint("status = 'open'", name="status"),
        CheckConstraint("id ~ '^dsp_[a-z0-9_]+$'", name="id_prefix"),
    )

    customer_id: Mapped[str] = mapped_column(String(100), index=True)
    charge_id: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")
    idempotency_key: Mapped[str] = mapped_column(String(200))


class Ticket(SandboxRow):
    """Store handoffs and untrusted historical notes for later reader tests."""

    __tablename__ = "tickets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "customer_id"], ["customers.sandbox_id", "customers.id"]
        ),
        UniqueConstraint("sandbox_id", "idempotency_key"),
        CheckConstraint("status IN ('open', 'closed')", name="status"),
        CheckConstraint("id ~ '^tkt_[a-z0-9_]+$'", name="id_prefix"),
    )

    customer_id: Mapped[str] = mapped_column(String(100), index=True)
    summary: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40))
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open")
    idempotency_key: Mapped[str] = mapped_column(String(200))


class AuditLog(SandboxRow):
    """Record administrative bootstrap events now and action audit events later."""

    __tablename__ = "audit_log"
    __table_args__ = (CheckConstraint("id ~ '^aud_[a-z0-9_]+$'", name="id_prefix"),)

    actor: Mapped[str] = mapped_column(String(100))
    operation: Mapped[str] = mapped_column(String(100))
    details: Mapped[dict[str, object]] = mapped_column(JSONB)


class OperationReceipt(SandboxRow):
    """Keep each committed action's request and original response for durable replay."""

    __tablename__ = "operation_receipts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "customer_id"], ["customers.sandbox_id", "customers.id"]
        ),
        UniqueConstraint("sandbox_id", "idempotency_key"),
        CheckConstraint("id ~ '^op_[a-z0-9_]+$'", name="id_prefix"),
        CheckConstraint("length(idempotency_key) > 0", name="key_nonempty"),
    )

    customer_id: Mapped[str] = mapped_column(String(100))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    request: Mapped[dict[str, object]] = mapped_column(JSONB)
    response: Mapped[dict[str, object]] = mapped_column(JSONB)


class PolicyChunk(SandboxRow):
    """Store only reviewed handbook text, with lexical and semantic search indexes."""

    __tablename__ = "policy_chunks"
    __table_args__ = (
        CheckConstraint("id ~ '^pch_[a-z0-9_]+$'", name="id_prefix"),
        UniqueConstraint("sandbox_id", "source", "position"),
        Index("ix_policy_chunks_search_vector", "search_vector", postgresql_using="gin"),
    )

    source: Mapped[str] = mapped_column(String(160))
    position: Mapped[int]
    title: Mapped[str] = mapped_column(String(160))
    content: Mapped[str] = mapped_column(Text)
    model_revision: Mapped[str] = mapped_column(String(40))
    embedding: Mapped[list[float]] = mapped_column(Vector(384))
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english'::regconfig, title || ' ' || content)", persisted=True),
    )


# Dependency order is explicit: child rows never precede the records they reference.
BUSINESS_MODELS: tuple[type[SandboxRow], ...] = (
    Customer,
    User,
    Card,
    Charge,
    Refund,
    Fee,
    FeeReversal,
    Dispute,
    Ticket,
)


class Message(SandboxRow):
    """Persist authenticated intake and final replies without exposing private attachment inputs."""

    __tablename__ = "messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "thread_id", "customer_id"],
            ["agent_threads.sandbox_id", "agent_threads.id", "agent_threads.customer_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("sandbox_id", "thread_id", "request_key"),
        UniqueConstraint("sandbox_id", "id", "customer_id"),
        CheckConstraint("id ~ '^msg_[a-z0-9_]+$'", name="id_prefix"),
        CheckConstraint("role IN ('user', 'assistant')", name="role"),
        CheckConstraint("length(content) BETWEEN 1 AND 2000", name="content_size"),
    )

    thread_id: Mapped[str] = mapped_column(String(100))
    customer_id: Mapped[str] = mapped_column(String(100))
    request_key: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    input_attachments: Mapped[list[str]] = mapped_column(JSONB, default=list)
    request_digest: Mapped[str] = mapped_column(String(64))


class Run(SandboxRow):
    """Keep a durable API view of one graph run while execution remains in-process."""

    __tablename__ = "runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "thread_id", "customer_id"],
            ["agent_threads.sandbox_id", "agent_threads.id", "agent_threads.customer_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["sandbox_id", "message_id", "customer_id"],
            ["messages.sandbox_id", "messages.id", "messages.customer_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("sandbox_id", "message_id"),
        UniqueConstraint("sandbox_id", "id", "customer_id"),
        CheckConstraint("id ~ '^run_[a-z0-9_]+$'", name="id_prefix"),
        CheckConstraint(
            "status IN ('pending', 'running', 'awaiting_confirmation', 'awaiting_approval', 'complete', 'limited', 'failed')",
            name="status",
        ),
        CheckConstraint(
            "event_sequence >= 0 AND input_tokens >= 0 AND output_tokens >= 0 AND cost_nano_usd >= 0",
            name="nonnegative_usage",
        ),
        Index(
            "uq_runs_active_thread",
            "sandbox_id",
            "thread_id",
            unique=True,
            postgresql_where=text(
                "status IN ('pending', 'running', 'awaiting_confirmation', 'awaiting_approval', 'failed')"
            ),
        ),
    )

    thread_id: Mapped[str] = mapped_column(String(100))
    customer_id: Mapped[str] = mapped_column(String(100))
    message_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    output: Mapped[str] = mapped_column(Text, default="")
    waiting_id: Mapped[str | None] = mapped_column(String(100))
    waiting_kind: Mapped[str | None] = mapped_column(String(30))
    error_code: Mapped[str | None] = mapped_column(String(100))
    event_sequence: Mapped[int] = mapped_column(BigInteger, default=0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_nano_usd: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(), onupdate=func.now()
    )


class RunEvent(SandboxRow):
    """Store ordered public progress with a per-run sequence suitable for SSE replay."""

    __tablename__ = "run_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sandbox_id", "run_id", "customer_id"],
            ["runs.sandbox_id", "runs.id", "runs.customer_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("sandbox_id", "run_id", "sequence"),
        CheckConstraint("id ~ '^evt_[a-z0-9_]+$'", name="id_prefix"),
        CheckConstraint("sequence > 0", name="sequence"),
    )

    run_id: Mapped[str] = mapped_column(String(100))
    customer_id: Mapped[str] = mapped_column(String(100))
    sequence: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
