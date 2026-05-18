"""Add remaining evals columns (file_name, ground_truth_sql, schema config, S3 keys)

Revision ID: 20260306_evals_cols
Revises: 20260303_evals
Create Date: 2026-03-06

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20260306_evals_cols"
down_revision: Union[str, None] = "20260303_evals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("evals", sa.Column("file_name", sa.String(length=256), nullable=True))
    op.add_column("evals", sa.Column("ground_truth_sql", sa.Text(), nullable=True))
    op.add_column("evals", sa.Column("ground_truth_schema_config_file_1", sa.Text(), nullable=True))
    op.add_column("evals", sa.Column("ground_truth_schema_config_file_2", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("evals", "ground_truth_schema_config_file_2")
    op.drop_column("evals", "ground_truth_schema_config_file_1")
    op.drop_column("evals", "ground_truth_sql")
    op.drop_column("evals", "file_name")
