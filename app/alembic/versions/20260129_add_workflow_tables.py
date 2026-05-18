"""add workflow and workflow_steps tables

Revision ID: 20260129_add_workflow_tables
Revises: a1b2c3d4e5f6
Create Date: 2026-01-29 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20260129_add_workflow_tables"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Create workflows table
    op.create_table(
        "workflows",
        sa.Column(
            "workflow_id", 
            postgresql.UUID(as_uuid=True), 
            primary_key=True, 
            nullable=False,
            comment="Unique identifier for the workflow"
        ),
        sa.Column(
            "name", 
            sa.String(length=255), 
            nullable=False, 
            comment="Workflow name"
        ),
        sa.Column(
            "description", 
            sa.Text(), 
            nullable=True, 
            comment="Optional workflow description"
        ),
        sa.Column(
            "owner_user_id", 
            sa.String(length=128), 
            nullable=False, 
            comment="User who owns this workflow"
        ),
        sa.Column(
            "project_id", 
            sa.String(length=128), 
            sa.ForeignKey("projects.project_id", ondelete="SET NULL"), 
            nullable=True,
            comment="Associated project ID"
        ),
        sa.Column(
            "status", 
            sa.String(length=50), 
            server_default=sa.text("'draft'"), 
            nullable=False,
            comment="Workflow status: draft, active, archived"
        ),
        sa.Column(
            "created_at", 
            sa.TIMESTAMP(timezone=True), 
            server_default=sa.text("CURRENT_TIMESTAMP"), 
            nullable=True,
            comment="Creation timestamp"
        ),
        sa.Column(
            "updated_at", 
            sa.TIMESTAMP(timezone=True), 
            server_default=sa.text("CURRENT_TIMESTAMP"), 
            nullable=True,
            comment="Last update timestamp"
        ),
        sa.Column(
            "deleted_at", 
            sa.TIMESTAMP(timezone=True), 
            nullable=True,
            comment="Timestamp when record was soft deleted. NULL = active"
        ),
    )
    
    # Create index on owner_user_id for efficient user-scoped queries
    op.create_index(
        "ix_workflows_owner_user_id", 
        "workflows", 
        ["owner_user_id"]
    )
    
    # Create workflow_steps table
    op.create_table(
        "workflow_steps",
        sa.Column(
            "step_id", 
            postgresql.UUID(as_uuid=True), 
            primary_key=True, 
            nullable=False,
            comment="Unique identifier for the step"
        ),
        sa.Column(
            "workflow_id", 
            postgresql.UUID(as_uuid=True), 
            sa.ForeignKey("workflows.workflow_id", ondelete="CASCADE"),
            nullable=False,
            comment="Parent workflow ID"
        ),
        sa.Column(
            "name", 
            sa.String(length=255), 
            nullable=False, 
            comment="Step name"
        ),
        sa.Column(
            "description", 
            sa.Text(), 
            nullable=True, 
            comment="Optional step description"
        ),
        sa.Column(
            "step_index", 
            sa.Integer(), 
            nullable=False,
            comment="Order index within the workflow"
        ),
        sa.Column(
            "step_type", 
            sa.String(length=50), 
            nullable=False,
            comment="Step type: config, sql, python"
        ),
        sa.Column(
            "step_state", 
            sa.String(length=50), 
            server_default=sa.text("'draft'"), 
            nullable=False,
            comment="Step state: draft, active, archived"
        ),
        sa.Column(
            "step_spec", 
            postgresql.JSONB(astext_type=sa.Text()), 
            nullable=True,
            comment="Step-specific configuration (SQL query, Python code location, config ID)"
        ),
        sa.Column(
            "input_bindings", 
            postgresql.JSONB(astext_type=sa.Text()), 
            nullable=True,
            comment="Named inputs mapping: {name: {type: workflow_step|file, id: UUID}}"
        ),
        sa.Column(
            "output_spec", 
            postgresql.JSONB(astext_type=sa.Text()), 
            nullable=True,
            comment="Output specification/metadata"
        ),
        sa.Column(
            "depends_on", 
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)), 
            nullable=True,
            comment="Array of upstream step UUIDs this step depends on"
        ),
        sa.Column(
            "created_at", 
            sa.TIMESTAMP(timezone=True), 
            server_default=sa.text("CURRENT_TIMESTAMP"), 
            nullable=True,
            comment="Creation timestamp"
        ),
        sa.Column(
            "updated_at", 
            sa.TIMESTAMP(timezone=True), 
            server_default=sa.text("CURRENT_TIMESTAMP"), 
            nullable=True,
            comment="Last update timestamp"
        ),
        sa.Column(
            "deleted_at", 
            sa.TIMESTAMP(timezone=True), 
            nullable=True,
            comment="Timestamp when record was soft deleted. NULL = active"
        ),
    )
    
    # Create index on workflow_id for efficient step lookups
    op.create_index(
        "ix_workflow_steps_workflow_id", 
        "workflow_steps", 
        ["workflow_id"]
    )
    
    # Create index on step_state for filtering active steps
    op.create_index(
        "ix_workflow_steps_step_state", 
        "workflow_steps", 
        ["step_state"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_workflow_steps_step_state", table_name="workflow_steps")
    op.drop_index("ix_workflow_steps_workflow_id", table_name="workflow_steps")
    op.drop_table("workflow_steps")
    op.drop_index("ix_workflows_owner_user_id", table_name="workflows")
    op.drop_table("workflows")
