"""add_adk_v1_17_columns_to_events

Revision ID: 21aca8a07dce
Revises: 44975109aec3
Create Date: 2025-10-30 12:57:09.696452

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '21aca8a07dce'
down_revision: Union[str, None] = '44975109aec3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema to support Google ADK v1.17.0."""
    # Add new columns required by ADK v1.17.0 to events table
    op.add_column('events', sa.Column('custom_metadata', sa.JSON(), nullable=True))
    op.add_column('events', sa.Column('usage_metadata', sa.JSON(), nullable=True))
    op.add_column('events', sa.Column('citation_metadata', sa.JSON(), nullable=True))


def downgrade() -> None:
    """Downgrade schema to remove ADK v1.17.0 columns."""
    # Remove columns added for ADK v1.17.0
    op.drop_column('events', 'citation_metadata')
    op.drop_column('events', 'usage_metadata')
    op.drop_column('events', 'custom_metadata')
