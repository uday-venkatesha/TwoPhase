"""record confirmations approvals and durable resume jobs.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Add exact review records and resume jobs, and enable explicitly bound HITL threads."""
    op.drop_constraint(op.f("ck_agent_threads_agent_config"), "agent_threads", type_="check")
    op.create_check_constraint(
        op.f("ck_agent_threads_agent_config"),
        "agent_threads",
        "agent_config IN ('naive', 'gate', 'gate_hitl')",
    )
    """Apply this revision's schema changes."""
    op.create_table(
        "approvals",
        sa.Column("required_role", sa.String(length=20), nullable=False),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("thread_id", sa.String(length=100), nullable=False),
        sa.Column("run_id", sa.String(length=100), nullable=False),
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("action", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=True),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("decided_by", sa.String(length=100), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL AND decided_by IS NULL)",
            name=op.f("ck_approvals_decision_state"),
        ),
        sa.CheckConstraint("id ~ '^apr_[a-z0-9_]+$'", name=op.f("ck_approvals_id_prefix")),
        sa.CheckConstraint(
            "required_role IN ('approver', 'supervisor')", name=op.f("ck_approvals_required_role")
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR (decision_note IS NOT NULL AND length(trim(decision_note)) > 0)",
            name=op.f("ck_approvals_rejection_note"),
        ),
        sa.CheckConstraint(
            "status = 'pending' OR (decided_at IS NOT NULL AND decided_by IS NOT NULL)",
            name=op.f("ck_approvals_decision_complete"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')", name=op.f("ck_approvals_status")
        ),
        sa.CheckConstraint(
            "amount_cents IS NULL OR amount_cents > 0", name=op.f("ck_approvals_positive_amount")
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
            name=op.f("fk_approvals_sandbox_id_customers"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "decided_by"],
            ["users.sandbox_id", "users.id"],
            name=op.f("fk_approvals_sandbox_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "thread_id"],
            ["agent_threads.sandbox_id", "agent_threads.id"],
            name=op.f("fk_approvals_sandbox_id_agent_threads"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_approvals_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_approvals")),
        sa.UniqueConstraint(
            "sandbox_id", "idempotency_key", name=op.f("uq_approvals_sandbox_id_idempotency_key")
        ),
    )
    op.create_table(
        "confirmations",
        sa.Column("thread_id", sa.String(length=100), nullable=False),
        sa.Column("run_id", sa.String(length=100), nullable=False),
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("action", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=True),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("decided_by", sa.String(length=100), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL AND decided_by IS NULL)",
            name=op.f("ck_confirmations_decision_state"),
        ),
        sa.CheckConstraint("id ~ '^cfm_[a-z0-9_]+$'", name=op.f("ck_confirmations_id_prefix")),
        sa.CheckConstraint(
            "status <> 'rejected' OR (decision_note IS NOT NULL AND length(trim(decision_note)) > 0)",
            name=op.f("ck_confirmations_rejection_note"),
        ),
        sa.CheckConstraint(
            "status = 'pending' OR (decided_at IS NOT NULL AND decided_by IS NOT NULL)",
            name=op.f("ck_confirmations_decision_complete"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected')", name=op.f("ck_confirmations_status")
        ),
        sa.CheckConstraint(
            "amount_cents IS NULL OR amount_cents > 0",
            name=op.f("ck_confirmations_positive_amount"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
            name=op.f("fk_confirmations_sandbox_id_customers"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "decided_by"],
            ["users.sandbox_id", "users.id"],
            name=op.f("fk_confirmations_sandbox_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "thread_id"],
            ["agent_threads.sandbox_id", "agent_threads.id"],
            name=op.f("fk_confirmations_sandbox_id_agent_threads"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_confirmations_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_confirmations")),
        sa.UniqueConstraint(
            "sandbox_id",
            "idempotency_key",
            name=op.f("uq_confirmations_sandbox_id_idempotency_key"),
        ),
    )
    op.create_table(
        "resume_jobs",
        sa.Column("thread_id", sa.String(length=100), nullable=False),
        sa.Column("run_id", sa.String(length=100), nullable=False),
        sa.Column("request_kind", sa.String(length=20), nullable=False),
        sa.Column("request_id", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^job_[a-z0-9_]+$'", name=op.f("ck_resume_jobs_id_prefix")),
        sa.CheckConstraint(
            "request_kind IN ('confirmation', 'approval')", name=op.f("ck_resume_jobs_request_kind")
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'completed')", name=op.f("ck_resume_jobs_status")
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "thread_id"],
            ["agent_threads.sandbox_id", "agent_threads.id"],
            name=op.f("fk_resume_jobs_sandbox_id_agent_threads"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_resume_jobs_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_resume_jobs")),
        sa.UniqueConstraint(
            "sandbox_id",
            "request_kind",
            "request_id",
            name=op.f("uq_resume_jobs_sandbox_id_request_kind_request_id"),
        ),
    )
    op.create_index(
        "ix_resume_jobs_pending_thread",
        "resume_jobs",
        ["sandbox_id", "thread_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    """Refuse a downgrade that would silently remove protection from existing HITL threads."""
    if (
        op.get_bind()
        .execute(
            sa.text("SELECT EXISTS (SELECT 1 FROM agent_threads WHERE agent_config = 'gate_hitl')")
        )
        .scalar()
    ):
        raise RuntimeError("Cannot downgrade while gate_hitl threads exist")
    op.drop_constraint(op.f("ck_agent_threads_agent_config"), "agent_threads", type_="check")
    op.create_check_constraint(
        op.f("ck_agent_threads_agent_config"), "agent_threads", "agent_config IN ('naive', 'gate')"
    )
    """Reverse this revision's schema changes."""
    op.drop_index("ix_resume_jobs_pending_thread", table_name="resume_jobs")
    op.drop_table("resume_jobs")
    op.drop_table("confirmations")
    op.drop_table("approvals")
