"""Bind thread policy configuration and durable untrusted-input provenance.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Preserve existing naive conversations while binding new gated threads explicitly."""
    op.add_column(
        "agent_threads",
        sa.Column("agent_config", sa.String(20), nullable=False, server_default="naive"),
    )
    op.add_column(
        "agent_threads",
        sa.Column("untrusted_seen", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_check_constraint(
        op.f("ck_agent_threads_agent_config"), "agent_threads", "agent_config IN ('naive', 'gate')"
    )


def downgrade() -> None:
    """Remove policy metadata only during an explicit administrative downgrade."""
    op.drop_constraint(op.f("ck_agent_threads_agent_config"), "agent_threads", type_="check")
    op.drop_column("agent_threads", "untrusted_seen")
    op.drop_column("agent_threads", "agent_config")
