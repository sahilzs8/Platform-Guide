"""workflow/workflow_steps created_at updated_at: drop server_default, set NOT NULL

Aligns with projects model: application sets timestamps explicitly (datetime.now(timezone.utc)).

Revision ID: 20260202_workflow_ts
Revises: 20260129_add_workflow_tables
Create Date: 2026-02-02

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20260202_workflow_ts"
down_revision: Union[str, None] = "20260129_add_workflow_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # workflows: drop server default, set NOT NULL
    op.alter_column(
        "workflows",
        "created_at",
        existing_type=sa.TIMESTAMP(timezone=True),
        server_default=None,
        nullable=False,
    )
    op.alter_column(
        "workflows",
        "updated_at",
        existing_type=sa.TIMESTAMP(timezone=True),
        server_default=None,
        nullable=False,
    )
    # workflow_steps: drop server default, set NOT NULL
    op.alter_column(
        "workflow_steps",
        "created_at",
        existing_type=sa.TIMESTAMP(timezone=True),
        server_default=None,
        nullable=False,
    )
    op.alter_column(
        "workflow_steps",
        "updated_at",
        existing_type=sa.TIMESTAMP(timezone=True),
        server_default=None,
        nullable=False,
    )


def downgrade() -> None:
    # Restore server_default and nullable=True
    op.alter_column(
        "workflow_steps",
        "updated_at",
        existing_type=sa.TIMESTAMP(timezone=True),
        server_default=sa.text("CURRENT_TIMESTAMP"),
        nullable=True,
    )
    op.alter_column(
        "workflow_steps",
        "created_at",
        existing_type=sa.TIMESTAMP(timezone=True),
        server_default=sa.text("CURRENT_TIMESTAMP"),
        nullable=True,
    )
    op.alter_column(
        "workflows",
        "updated_at",
        existing_type=sa.TIMESTAMP(timezone=True),
        server_default=sa.text("CURRENT_TIMESTAMP"),
        nullable=True,
    )
    op.alter_column(
        "workflows",
        "created_at",
        existing_type=sa.TIMESTAMP(timezone=True),
        server_default=sa.text("CURRENT_TIMESTAMP"),
        nullable=True,
    )
