"""Drop schema_config_s3_key_file_1/2 from evals (no longer used)

Revision ID: 20260306_drop_s3
Revises: 20260306_evals_cols
Create Date: 2026-03-06

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20260306_drop_s3"
down_revision: Union[str, None] = "20260306_evals_cols"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name == "postgresql":
        op.execute(sa.text("ALTER TABLE evals DROP COLUMN IF EXISTS schema_config_s3_key_file_2"))
        op.execute(sa.text("ALTER TABLE evals DROP COLUMN IF EXISTS schema_config_s3_key_file_1"))
    else:
        op.drop_column("evals", "schema_config_s3_key_file_2")
        op.drop_column("evals", "schema_config_s3_key_file_1")


def downgrade() -> None:
    op.add_column("evals", sa.Column("schema_config_s3_key_file_1", sa.String(length=512), nullable=True))
    op.add_column("evals", sa.Column("schema_config_s3_key_file_2", sa.String(length=512), nullable=True))
