"""add governance_observations table

Revision ID: b7c8d9e0f1a2
Revises: a1b2c3d4e5f6
Create Date: 2026-02-02 21:50:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b7c8d9e0f1a2"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create governance_observations table."""
    op.create_table(
        "governance_observations",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("user_id", sa.Integer, nullable=False),
        sa.Column("chat_id", sa.Integer, nullable=False),
        sa.Column("session_id", sa.String(128), nullable=True),
        sa.Column("agent_name", sa.String(128), nullable=False),
        sa.Column(
            "detected_labels",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "pillar_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "source_messages",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("should_notify_user", sa.Boolean, server_default=sa.text("false")),
        sa.Column("user_notification", sa.String(2048), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    
    # Create indexes
    op.create_index(
        "ix_gov_obs_user_chat",
        "governance_observations",
        ["user_id", "chat_id"],
    )
    op.create_index(
        "ix_gov_obs_session",
        "governance_observations",
        ["session_id"],
    )
    op.create_index(
        "ix_gov_obs_created",
        "governance_observations",
        ["created_at"],
    )


def downgrade() -> None:
    """Drop governance_observations table."""
    op.drop_index("ix_gov_obs_created", table_name="governance_observations")
    op.drop_index("ix_gov_obs_session", table_name="governance_observations")
    op.drop_index("ix_gov_obs_user_chat", table_name="governance_observations")
    op.drop_table("governance_observations")
