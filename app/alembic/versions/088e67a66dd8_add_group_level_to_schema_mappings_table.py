"""add group_level_to_schema_mappings table

Revision ID: 088e67a66dd8
Revises: 20260323_merge_heads
Create Date: 2026-05-07 17:04:21.682915

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '088e67a66dd8'
down_revision: Union[str, None] = '20260323_merge_heads'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'group_level_to_schema_mappings',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('metabase_db_id', sa.Integer(), nullable=False),
        sa.Column('group_level_id', sa.Integer(), nullable=False),
        sa.Column('schema_name', sa.String(), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('deleted_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NULL'), nullable=True),
        sa.Column('metadata', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('metabase_db_id')
    )
    op.create_index(
        'ix_group_level_to_schema_mappings_group_level_id',
        'group_level_to_schema_mappings',
        ['group_level_id'],
        unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        'ix_group_level_to_schema_mappings_group_level_id',
        table_name='group_level_to_schema_mappings'
    )
    op.drop_table('group_level_to_schema_mappings')
