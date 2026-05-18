"""merge adk and evals heads

Revision ID: 20260323_merge_heads
Revises: 20260306_adk_v1, 20260306_drop_s3
Create Date: 2026-03-23 00:00:00.000000
"""

from typing import Sequence, Union


# revision identifiers, used by Alembic.
revision: str = "20260323_merge_heads"
down_revision: Union[str, Sequence[str], None] = ("20260306_adk_v1", "20260306_drop_s3")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Merge heads without changing schema."""
    pass


def downgrade() -> None:
    """Unmerge heads without changing schema."""
    pass
