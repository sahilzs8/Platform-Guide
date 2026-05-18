"""add talk_to_data_sessions table

Revision ID: a1b2c3d4e5f6
Revises: 20251112_add_project_id_to_files
Create Date: 2025-11-26 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "20251112_add_project_id_to_files"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "talk_to_data_sessions",
        sa.Column("session_id", sa.String(length=255), primary_key=True, nullable=False, comment="Incremental mode session identifier"),
        sa.Column("user_id", sa.String(length=128), nullable=False, comment="Owner of the incremental session"),
        sa.Column("project_id", sa.String(length=128), sa.ForeignKey("projects.project_id", ondelete="SET NULL"), nullable=True),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False, comment="Serialized TalkToDataState"),
        sa.Column("status", sa.String(length=30), server_default=sa.text("'active'"), nullable=False, comment="active/completed/aborted"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=True),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), onupdate=sa.text("CURRENT_TIMESTAMP"), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("talk_to_data_sessions")
