"""add project_id column to files table

Revision ID: 20251112_add_project_id_to_files
Revises: 44975109aec3
Create Date: 2025-11-12 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "20251112_add_project_id_to_files"
down_revision: Union[str, None] = "21aca8a07dce"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema by adding project_id to files."""
    op.add_column(
        "files",
        sa.Column("project_id", sa.String(length=128), nullable=True),
    )
    op.create_foreign_key(
        "files_project_id_fkey",
        "files",
        "projects",
        ["project_id"],
        ["project_id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema by removing project_id from files."""
    op.drop_constraint("files_project_id_fkey", "files", type_="foreignkey")
    op.drop_column("files", "project_id")

