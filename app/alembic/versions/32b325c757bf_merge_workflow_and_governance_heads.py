"""merge workflow and governance heads

Revision ID: 32b325c757bf
Revises: 20260202_workflow_ts, b7c8d9e0f1a2
Create Date: 2026-02-15 15:09:29.350765

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '32b325c757bf'
down_revision: Union[str, None] = ('20260202_workflow_ts', 'b7c8d9e0f1a2')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
