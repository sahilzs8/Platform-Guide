"""adk_v1_schema_events

Upgrade ADK session storage from v0 (pickle-based, per-column) to v1 (JSON event_data).

ADK 1.22.0+ uses a single event_data JSONB column instead of separate columns
(actions, author, branch, content, etc.). This migration:
  1. Truncates events + sessions (ephemeral conversation context — not business data)
  2. Drops all v0 columns from the events table
  3. Adds the v1 event_data JSONB column
  4. Creates the adk_internal_metadata table with schema_version = "1"

NOTE: If you need to preserve existing sessions, use ADK's migration tool BEFORE
running this migration:
    uv run adk migrate session \
        --source_db_url "postgresql://..." \
        --dest_db_url "postgresql://..."
(In-place migration is not supported by ADK — requires separate source/dest URLs.)

Revision ID: 20260306_adk_v1
Revises: 32b325c757bf
Create Date: 2026-03-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '20260306_adk_v1'
down_revision: Union[str, None] = '32b325c757bf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade events table to ADK v1 schema (JSON event_data)."""

    # 1. Truncate events and sessions — they are ephemeral conversation context.
    #    Foreign key cascade will remove events when sessions are truncated.
    #    We truncate directly to avoid slow DELETE on potentially large tables.
    op.execute("TRUNCATE TABLE events, sessions RESTART IDENTITY CASCADE")

    # 2. Drop all v0-era columns from events table
    v0_columns_to_drop = [
        "author",
        "actions",
        "long_running_tool_ids_json",
        "branch",
        "content",
        "grounding_metadata",
        "custom_metadata",
        "usage_metadata",
        "citation_metadata",
        "partial",
        "turn_complete",
        "error_code",
        "error_message",
        "interrupted",
        "input_transcription",
        "output_transcription",
    ]
    for col in v0_columns_to_drop:
        # Use IF EXISTS to be safe — some columns may not exist depending on
        # which ADK version the DB was initially created with.
        op.execute(f"ALTER TABLE events DROP COLUMN IF EXISTS {col}")

    # 3. Add v1 event_data column (JSONB for efficient querying on PostgreSQL)
    op.add_column(
        "events",
        sa.Column("event_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )

    # 4. Add ON DELETE CASCADE FK from events -> sessions (ADK v1 requires this)
    #    First drop any existing FK constraint if present, then add the cascade version.
    op.execute("""
        DO $$
        DECLARE
            fk_name TEXT;
        BEGIN
            SELECT tc.constraint_name INTO fk_name
            FROM information_schema.table_constraints AS tc
            JOIN information_schema.key_column_usage AS kcu
                ON tc.constraint_name = kcu.constraint_name
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_name = 'events'
              AND kcu.column_name = 'session_id'
            LIMIT 1;

            IF fk_name IS NOT NULL THEN
                EXECUTE 'ALTER TABLE events DROP CONSTRAINT ' || quote_ident(fk_name);
            END IF;
        END $$;
    """)
    op.create_foreign_key(
        "fk_events_sessions",
        "events", "sessions",
        ["app_name", "user_id", "session_id"],
        ["app_name", "user_id", "id"],
        ondelete="CASCADE",
    )

    # 5. Create adk_internal_metadata table (schema version tracking)
    op.create_table(
        "adk_internal_metadata",
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("value", sa.String(length=256), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )

    # 6. Record that this database is now on v1 schema
    op.execute(
        "INSERT INTO adk_internal_metadata (key, value) VALUES ('schema_version', '1')"
    )


def downgrade() -> None:
    """Downgrade events table back to ADK v0 schema.

    NOTE: Event data is NOT restored — sessions were cleared during upgrade.
    """
    # Remove v1 additions
    op.execute("DROP TABLE IF EXISTS adk_internal_metadata")
    op.execute("ALTER TABLE events DROP CONSTRAINT IF EXISTS fk_events_sessions")
    #Issue5 FK constraint not restored on downgrade
    op.create_foreign_key(
    "fk_events_sessions_v0",
    "events", "sessions",
    ["app_name", "user_id", "session_id"],
    ["app_name", "user_id", "id"],)

    op.drop_column("events", "event_data")

    # Restore v0 columns
    op.add_column("events", sa.Column("author", sa.String(length=256), nullable=True))
    op.add_column("events", sa.Column("actions", sa.LargeBinary(), nullable=True))
    op.add_column("events", sa.Column("long_running_tool_ids_json", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("branch", sa.String(length=256), nullable=True))
    op.add_column("events", sa.Column("content", sa.JSON(), nullable=True))
    op.add_column("events", sa.Column("grounding_metadata", sa.JSON(), nullable=True))
    op.add_column("events", sa.Column("custom_metadata", sa.JSON(), nullable=True))
    op.add_column("events", sa.Column("usage_metadata", sa.JSON(), nullable=True))
    op.add_column("events", sa.Column("citation_metadata", sa.JSON(), nullable=True))
    op.add_column("events", sa.Column("partial", sa.Boolean(), nullable=True))
    op.add_column("events", sa.Column("turn_complete", sa.Boolean(), nullable=True))
    op.add_column("events", sa.Column("error_code", sa.String(length=256), nullable=True))
    op.add_column("events", sa.Column("error_message", sa.String(length=1024), nullable=True))
    op.add_column("events", sa.Column("interrupted", sa.Boolean(), nullable=True))
    #Issue2 Missing columns not restored on downgrade
    op.add_column("events", sa.Column("input_transcription", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("output_transcription", sa.Text(), nullable=True))
