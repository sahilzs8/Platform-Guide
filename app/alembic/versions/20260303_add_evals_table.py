"""Add evals table for shared beta recon test cases

Revision ID: 20260303_evals
Revises: 32b325c757bf
Create Date: 2026-03-03

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20260303_evals"
down_revision: Union[str, None] = "32b325c757bf"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "evals",
        sa.Column("eval_id", sa.String(length=64), nullable=False),
        sa.Column("project_id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("file_id_1", sa.UUID(), nullable=False),
        sa.Column("file_id_2", sa.UUID(), nullable=False),
        sa.Column("user_msg", sa.Text(), nullable=False),
        sa.Column("expected_output", sa.Text(), nullable=True),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("context", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=True),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=True),
        sa.PrimaryKeyConstraint("eval_id"),
    )
    op.create_index("ix_evals_is_active_eval_id", "evals", ["is_active", "eval_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_evals_is_active_eval_id", table_name="evals")
    op.drop_table("evals")
