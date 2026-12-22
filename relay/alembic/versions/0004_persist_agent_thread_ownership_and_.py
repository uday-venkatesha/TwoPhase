"""persist agent thread ownership and checkpoints.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


# Frozen from langgraph-checkpoint-postgres 3.3.0; new-table indexes need no CONCURRENTLY.
CHECKPOINT_DDL = (
    "CREATE TABLE IF NOT EXISTS checkpoint_migrations (\n    v INTEGER PRIMARY KEY\n);",
    "CREATE TABLE IF NOT EXISTS checkpoints (\n    thread_id TEXT NOT NULL,\n    checkpoint_ns TEXT NOT NULL DEFAULT '',\n    checkpoint_id TEXT NOT NULL,\n    parent_checkpoint_id TEXT,\n    type TEXT,\n    checkpoint JSONB NOT NULL,\n    metadata JSONB NOT NULL DEFAULT '{}',\n    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)\n);",
    "CREATE TABLE IF NOT EXISTS checkpoint_blobs (\n    thread_id TEXT NOT NULL,\n    checkpoint_ns TEXT NOT NULL DEFAULT '',\n    channel TEXT NOT NULL,\n    version TEXT NOT NULL,\n    type TEXT NOT NULL,\n    blob BYTEA,\n    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)\n);",
    "CREATE TABLE IF NOT EXISTS checkpoint_writes (\n    thread_id TEXT NOT NULL,\n    checkpoint_ns TEXT NOT NULL DEFAULT '',\n    checkpoint_id TEXT NOT NULL,\n    task_id TEXT NOT NULL,\n    idx INTEGER NOT NULL,\n    channel TEXT NOT NULL,\n    type TEXT,\n    blob BYTEA NOT NULL,\n    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)\n);",
    "ALTER TABLE checkpoint_blobs ALTER COLUMN blob DROP not null;",
    "SELECT 1;",
    "\n    CREATE INDEX IF NOT EXISTS checkpoints_thread_id_idx ON checkpoints(thread_id);\n    ",
    "\n    CREATE INDEX IF NOT EXISTS checkpoint_blobs_thread_id_idx ON checkpoint_blobs(thread_id);\n    ",
    "\n    CREATE INDEX IF NOT EXISTS checkpoint_writes_thread_id_idx ON checkpoint_writes(thread_id);\n    ",
    "ALTER TABLE checkpoint_writes ADD COLUMN IF NOT EXISTS task_path TEXT NOT NULL DEFAULT '';",
)


def upgrade() -> None:
    """Apply this revision's schema changes."""
    op.create_unique_constraint(
        op.f("uq_users_sandbox_id_id_customer_id"), "users", ["sandbox_id", "id", "customer_id"]
    )
    op.create_table(
        "agent_threads",
        sa.Column("customer_id", sa.String(length=100), nullable=False),
        sa.Column("actor_id", sa.String(length=100), nullable=False),
        sa.Column("backend", sa.String(length=20), nullable=False),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column("sandbox_id", sa.String(length=100), nullable=False),
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("backend IN ('fake', 'openai')", name=op.f("ck_agent_threads_backend")),
        sa.CheckConstraint("id ~ '^thr_[a-z0-9_]+$'", name=op.f("ck_agent_threads_id_prefix")),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "actor_id", "customer_id"],
            ["users.sandbox_id", "users.id", "users.customer_id"],
            name=op.f("fk_agent_threads_sandbox_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id", "customer_id"],
            ["customers.sandbox_id", "customers.id"],
            name=op.f("fk_agent_threads_sandbox_id_customers"),
        ),
        sa.ForeignKeyConstraint(
            ["sandbox_id"],
            ["sandboxes.sandbox_id"],
            name=op.f("fk_agent_threads_sandbox_id_sandboxes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("sandbox_id", "id", name=op.f("pk_agent_threads")),
        sa.UniqueConstraint("id", name=op.f("uq_agent_threads_id")),
    )

    op.execute("CREATE SCHEMA relay_checkpoints")
    op.execute("SET LOCAL search_path TO relay_checkpoints, public")
    for version, statement in enumerate(CHECKPOINT_DDL):
        op.execute(statement)
        op.execute(
            sa.text("INSERT INTO checkpoint_migrations (v) VALUES (:version)").bindparams(
                version=version
            )
        )
    for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
        op.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT {table}_owner FOREIGN KEY (thread_id) REFERENCES public.agent_threads(id) ON DELETE CASCADE"
        )
    op.execute("SET LOCAL search_path TO public")


def downgrade() -> None:
    """Reverse this revision's schema changes."""
    op.execute("DROP SCHEMA relay_checkpoints CASCADE")
    op.drop_table("agent_threads")
    op.drop_constraint(op.f("uq_users_sandbox_id_id_customer_id"), "users", type_="unique")
