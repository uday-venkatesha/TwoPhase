"""Add durable operation receipts.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Apply this revision's schema changes."""
    op.create_table(
        "operation_receipts",
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("request", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("response", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^op_[a-z0-9_]+$'", name=op.f("ck_operation_receipts_id_prefix")),
        sa.CheckConstraint(
            "length(idempotency_key) > 0", name=op.f("ck_operation_receipts_key_nonempty")
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
            name=op.f("fk_operation_receipts_sandbox_id_customers"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_operation_receipts_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_operation_receipts")),
        sa.UniqueConstraint(
            "sandbox_id",
            "idempotency_key",
            name=op.f("uq_operation_receipts_sandbox_id_idempotency_key"),
        ),
    )


def downgrade() -> None:
    """Reverse this revision's schema changes."""
    op.drop_table("operation_receipts")
