"""Quarantine untrusted reader inputs outside checkpoints.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Apply this revision's schema changes."""
    op.drop_constraint(op.f("ck_agent_threads_agent_config"), "agent_threads", type_="check")
    op.create_check_constraint(
        "agent_config", "agent_threads", "agent_config IN ('naive', 'gate', 'gate_hitl', 'full')"
    )
    op.create_table(
        "reader_batches",
        sa.Column("thread_id", sa.String(length=100), nullable=False),
        sa.Column("run_id", sa.String(length=100), nullable=False),
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("request_key", sa.String(length=200), nullable=False),
        sa.Column("documents", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("verified", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^rdr_[a-z0-9_]+$'", name=op.f("ck_reader_batches_id_prefix")),
        sa.CheckConstraint(
            "status IN ('pending', 'complete')", name=op.f("ck_reader_batches_status")
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
            name=op.f("fk_reader_batches_sandbox_id_customers"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "thread_id"],
            ["agent_threads.sandbox_id", "agent_threads.id"],
            name=op.f("fk_reader_batches_sandbox_id_agent_threads"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_reader_batches_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_reader_batches")),
        sa.UniqueConstraint(
            "sandbox_id", "request_key", name=op.f("uq_reader_batches_sandbox_id_request_key")
        ),
    )


def downgrade() -> None:
    """Reverse this revision's schema changes."""
    if (
        op.get_bind()
        .execute(sa.text("SELECT EXISTS (SELECT 1 FROM agent_threads WHERE agent_config='full')"))
        .scalar()
    ):
        raise RuntimeError("Cannot downgrade while full threads exist")
    op.drop_constraint(op.f("ck_agent_threads_agent_config"), "agent_threads", type_="check")
    op.create_check_constraint(
        "agent_config", "agent_threads", "agent_config IN ('naive', 'gate', 'gate_hitl')"
    )
    op.drop_table("reader_batches")
