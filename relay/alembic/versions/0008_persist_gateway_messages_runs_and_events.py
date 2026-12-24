"""persist gateway messages runs and events.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Apply this revision's schema changes."""
    # Referenced composite uniqueness must exist before child-table foreign keys.
    op.add_column("agent_threads", sa.Column("client_key", sa.String(length=100), nullable=True))
    op.create_unique_constraint(
        op.f("uq_agent_threads_sandbox_id_actor_id_client_key"),
        "agent_threads",
        ["sandbox_id", "actor_id", "client_key"],
    )
    op.create_unique_constraint(
        op.f("uq_agent_threads_sandbox_id_id_customer_id"),
        "agent_threads",
        ["sandbox_id", "id", "customer_id"],
    )
    op.create_table(
        "messages",
        sa.Column("thread_id", sa.String(length=100), nullable=False),
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("request_key", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("input_attachments", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("request_digest", sa.String(length=64), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^msg_[a-z0-9_]+$'", name=op.f("ck_messages_id_prefix")),
        sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f("ck_messages_role")),
        sa.CheckConstraint(
            "length(content) BETWEEN 1 AND 2000", name=op.f("ck_messages_content_size")
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "thread_id", "customer_id"],
            ["agent_threads.sandbox_id", "agent_threads.id", "agent_threads.customer_id"],
            name=op.f("fk_messages_sandbox_id_agent_threads"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_messages_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_messages")),
        sa.UniqueConstraint(
            "sandbox_id", "id", "customer_id", name=op.f("uq_messages_sandbox_id_id_customer_id")
        ),
        sa.UniqueConstraint(
            "sandbox_id",
            "thread_id",
            "request_key",
            name=op.f("uq_messages_sandbox_id_thread_id_request_key"),
        ),
    )
    op.create_table(
        "runs",
        sa.Column("thread_id", sa.String(length=100), nullable=False),
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("message_id", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("output", sa.Text(), nullable=False),
        sa.Column("waiting_id", sa.String(length=100), nullable=True),
        sa.Column("waiting_kind", sa.String(length=30), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("event_sequence", sa.BigInteger(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cost_nano_usd", sa.BigInteger(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^run_[a-z0-9_]+$'", name=op.f("ck_runs_id_prefix")),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'awaiting_confirmation', 'awaiting_approval', 'complete', 'limited', 'failed')",
            name=op.f("ck_runs_status"),
        ),
        sa.CheckConstraint(
            "event_sequence >= 0 AND input_tokens >= 0 AND output_tokens >= 0 AND cost_nano_usd >= 0",
            name=op.f("ck_runs_nonnegative_usage"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "message_id", "customer_id"],
            ["messages.sandbox_id", "messages.id", "messages.customer_id"],
            name=op.f("fk_runs_sandbox_id_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "thread_id", "customer_id"],
            ["agent_threads.sandbox_id", "agent_threads.id", "agent_threads.customer_id"],
            name=op.f("fk_runs_sandbox_id_agent_threads"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_runs_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_runs")),
        sa.UniqueConstraint(
            "sandbox_id", "id", "customer_id", name=op.f("uq_runs_sandbox_id_id_customer_id")
        ),
        sa.UniqueConstraint("sandbox_id", "message_id", name=op.f("uq_runs_sandbox_id_message_id")),
    )
    op.create_index(
        "uq_runs_active_thread",
        "runs",
        ["sandbox_id", "thread_id"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('pending', 'running', 'awaiting_confirmation', 'awaiting_approval', 'failed')"
        ),
    )
    op.create_table(
        "run_events",
        sa.Column("run_id", sa.String(length=100), nullable=False),
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=60), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^evt_[a-z0-9_]+$'", name=op.f("ck_run_events_id_prefix")),
        sa.CheckConstraint("sequence > 0", name=op.f("ck_run_events_sequence")),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "run_id", "customer_id"],
            ["runs.sandbox_id", "runs.id", "runs.customer_id"],
            name=op.f("fk_run_events_sandbox_id_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_run_events_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_run_events")),
        sa.UniqueConstraint(
            "sandbox_id",
            "run_id",
            "sequence",
            name=op.f("uq_run_events_sandbox_id_run_id_sequence"),
        ),
    )


def downgrade() -> None:
    """Reverse this revision's schema changes."""
    if (
        op.get_bind()
        .execute(
            sa.text("SELECT EXISTS (SELECT 1 FROM agent_threads WHERE client_key IS NOT NULL)")
        )
        .scalar()
    ):
        raise RuntimeError("Cannot downgrade while API conversations exist")
    op.drop_table("run_events")
    op.drop_index(
        "uq_runs_active_thread",
        table_name="runs",
        postgresql_where=sa.text(
            "status IN ('pending', 'running', 'awaiting_confirmation', 'awaiting_approval', 'failed')"
        ),
    )
    op.drop_table("runs")
    op.drop_table("messages")
    op.drop_constraint(
        op.f("uq_agent_threads_sandbox_id_id_customer_id"), "agent_threads", type_="unique"
    )
    op.drop_constraint(
        op.f("uq_agent_threads_sandbox_id_actor_id_client_key"), "agent_threads", type_="unique"
    )
    op.drop_column("agent_threads", "client_key")
