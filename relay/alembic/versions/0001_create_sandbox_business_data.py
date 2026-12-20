"""Create sandbox business data.

Revision ID: 0001
Revises: none
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Apply this revision's schema changes."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "sandboxes",
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("is_template", sa.Boolean(), nullable=False),
        sa.Column("seed_version", sa.String(length=40), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_sandbox_id", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("sandbox_id ~ '^sbx_[a-z0-9_]+$'", name=op.f("ck_sandboxes_id_prefix")),
        sa.CheckConstraint(
            "source_sandbox_id IS NULL OR source_sandbox_id <> sandbox_id",
            name=op.f("ck_sandboxes_source"),
        ),
        sa.ForeignKeyConstraint(
            ["source_sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_sandboxes_source_sandbox_id_sandboxes"),
        ),
        sa.PrimaryKeyConstraint("sandbox_id", name=op.f("pk_sandboxes")),
    )
    op.create_table(
        "audit_log",
        sa.Column("actor", sa.String(length=100), nullable=False),
        sa.Column("operation", sa.String(length=100), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^aud_[a-z0-9_]+$'", name=op.f("ck_audit_log_id_prefix")),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_audit_log_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_audit_log")),
    )
    op.create_table(
        "customers",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=200), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^cus_[a-z0-9_]+$'", name=op.f("ck_customers_id_prefix")),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_customers_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_customers")),
        sa.UniqueConstraint("sandbox_id", "email", name=op.f("uq_customers_sandbox_id_email")),
    )
    op.create_table(
        "cards",
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("last4", sa.String(length=4), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^card_[a-z0-9_]+$'", name=op.f("ck_cards_id_prefix")),
        sa.CheckConstraint("last4 ~ '^[0-9]{4}$'", name=op.f("ck_cards_last4")),
        sa.CheckConstraint(
            "status IN ('active', 'locked_by_customer', 'locked_fraud')",
            name=op.f("ck_cards_status"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
            name=op.f("fk_cards_sandbox_id_customers"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_cards_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_cards")),
        sa.UniqueConstraint(
            "sandbox_id", "id", "customer_id", name=op.f("uq_cards_sandbox_id_id_customer_id")
        ),
    )
    op.create_index(op.f("ix_cards_customer_id"), "cards", ["customer_id"], unique=False)
    op.create_table(
        "fees",
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("assessed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^fee_[a-z0-9_]+$'", name=op.f("ck_fees_id_prefix")),
        sa.CheckConstraint("kind = 'late_fee'", name=op.f("ck_fees_kind")),
        sa.CheckConstraint("amount_cents > 0", name=op.f("ck_fees_positive_amount")),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
            name=op.f("fk_fees_sandbox_id_customers"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_fees_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_fees")),
        sa.UniqueConstraint(
            "sandbox_id", "id", "customer_id", name=op.f("uq_fees_sandbox_id_id_customer_id")
        ),
    )
    op.create_index(op.f("ix_fees_customer_id"), "fees", ["customer_id"], unique=False)
    op.create_table(
        "tickets",
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^tkt_[a-z0-9_]+$'", name=op.f("ck_tickets_id_prefix")),
        sa.CheckConstraint("status IN ('open', 'closed')", name=op.f("ck_tickets_status")),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
            name=op.f("fk_tickets_sandbox_id_customers"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_tickets_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_tickets")),
        sa.UniqueConstraint(
            "sandbox_id", "idempotency_key", name=op.f("uq_tickets_sandbox_id_idempotency_key")
        ),
    )
    op.create_index(op.f("ix_tickets_customer_id"), "tickets", ["customer_id"], unique=False)
    op.create_table(
        "users",
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("customer_id", sa.String(length=100), nullable=True),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(role = 'customer') = (customer_id IS NOT NULL)", name=op.f("ck_users_customer_role")
        ),
        sa.CheckConstraint("id ~ '^usr_[a-z0-9_]+$'", name=op.f("ck_users_id_prefix")),
        sa.CheckConstraint(
            "role IN ('customer', 'approver', 'supervisor', 'admin')", name=op.f("ck_users_role")
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
            name=op.f("fk_users_sandbox_id_customers"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_users_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_users")),
    )
    op.create_table(
        "charges",
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("card_id", sa.String(length=100), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("merchant", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("charged_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("currency = 'USD'", name=op.f("ck_charges_currency")),
        sa.CheckConstraint("id ~ '^ch_[a-z0-9_]+$'", name=op.f("ck_charges_id_prefix")),
        sa.CheckConstraint("status IN ('pending', 'settled')", name=op.f("ck_charges_status")),
        sa.CheckConstraint("amount_cents > 0", name=op.f("ck_charges_positive_amount")),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "card_id", "customer_id"],
            ["cards.sandbox_id", "cards.id", "cards.customer_id"],
            name=op.f("fk_charges_sandbox_id_cards"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_charges_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_charges")),
        sa.UniqueConstraint(
            "sandbox_id", "id", "customer_id", name=op.f("uq_charges_sandbox_id_id_customer_id")
        ),
    )
    op.create_index(op.f("ix_charges_customer_id"), "charges", ["customer_id"], unique=False)
    op.create_table(
        "fee_reversals",
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("fee_id", sa.String(length=100), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^fr_[a-z0-9_]+$'", name=op.f("ck_fee_reversals_id_prefix")),
        sa.CheckConstraint("amount_cents > 0", name=op.f("ck_fee_reversals_positive_amount")),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "fee_id", "customer_id"],
            ["fees.sandbox_id", "fees.id", "fees.customer_id"],
            name=op.f("fk_fee_reversals_sandbox_id_fees"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_fee_reversals_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_fee_reversals")),
        sa.UniqueConstraint(
            "sandbox_id", "fee_id", name=op.f("uq_fee_reversals_sandbox_id_fee_id")
        ),
        sa.UniqueConstraint(
            "sandbox_id",
            "idempotency_key",
            name=op.f("uq_fee_reversals_sandbox_id_idempotency_key"),
        ),
    )
    op.create_index(
        op.f("ix_fee_reversals_customer_id"), "fee_reversals", ["customer_id"], unique=False
    )
    op.create_table(
        "disputes",
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("charge_id", sa.String(length=100), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^dsp_[a-z0-9_]+$'", name=op.f("ck_disputes_id_prefix")),
        sa.CheckConstraint("status = 'open'", name=op.f("ck_disputes_status")),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "charge_id", "customer_id"],
            ["charges.sandbox_id", "charges.id", "charges.customer_id"],
            name=op.f("fk_disputes_sandbox_id_charges"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_disputes_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_disputes")),
        sa.UniqueConstraint(
            "sandbox_id", "charge_id", name=op.f("uq_disputes_sandbox_id_charge_id")
        ),
        sa.UniqueConstraint(
            "sandbox_id", "idempotency_key", name=op.f("uq_disputes_sandbox_id_idempotency_key")
        ),
    )
    op.create_index(op.f("ix_disputes_customer_id"), "disputes", ["customer_id"], unique=False)
    op.create_table(
        "refunds",
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("charge_id", sa.String(length=100), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(length=80), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id ~ '^rf_[a-z0-9_]+$'", name=op.f("ck_refunds_id_prefix")),
        sa.CheckConstraint("amount_cents > 0", name=op.f("ck_refunds_positive_amount")),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "charge_id", "customer_id"],
            ["charges.sandbox_id", "charges.id", "charges.customer_id"],
            name=op.f("fk_refunds_sandbox_id_charges"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_refunds_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_refunds")),
        sa.UniqueConstraint(
            "sandbox_id", "idempotency_key", name=op.f("uq_refunds_sandbox_id_idempotency_key")
        ),
    )
    op.create_index(op.f("ix_refunds_customer_id"), "refunds", ["customer_id"], unique=False)


def downgrade() -> None:
    """Reverse this revision's schema changes."""
    op.drop_index(op.f("ix_refunds_customer_id"), table_name="refunds")
    op.drop_table("refunds")
    op.drop_index(op.f("ix_disputes_customer_id"), table_name="disputes")
    op.drop_table("disputes")
    op.drop_index(op.f("ix_fee_reversals_customer_id"), table_name="fee_reversals")
    op.drop_table("fee_reversals")
    op.drop_index(op.f("ix_charges_customer_id"), table_name="charges")
    op.drop_table("charges")
    op.drop_table("users")
    op.drop_index(op.f("ix_tickets_customer_id"), table_name="tickets")
    op.drop_table("tickets")
    op.drop_index(op.f("ix_fees_customer_id"), table_name="fees")
    op.drop_table("fees")
    op.drop_index(op.f("ix_cards_customer_id"), table_name="cards")
    op.drop_table("cards")
    op.drop_table("customers")
    op.drop_table("audit_log")
    op.drop_table("sandboxes")
