"""
Talk-to-Data Incremental Execution State Models

This module defines the state schema for incremental execution mode where
users can review and confirm data transformation steps one at a time.
"""

from pydantic import BaseModel, Field
from typing import Dict, List, Optional, Any, Literal
from datetime import datetime


class FileVersionMetadata(BaseModel):
    """Metadata for a single version of a file in incremental execution"""

    file_id: str = Field(..., description="Unique identifier for the file")
    table_name: str = Field(..., description="Table name used in SQL queries")
    version_path: str = Field(..., description="Absolute path to CSV file")
    row_count: int = Field(..., description="Number of rows in this version")
    column_count: int = Field(..., description="Number of columns in this version")
    columns: List[str] = Field(..., description="List of column names")
    sample_rows: Optional[List[Dict[str, Any]]] = Field(
        None,
        description="First 5-10 rows as list of dicts for preview"
    )
    data_types: Optional[Dict[str, str]] = Field(
        None,
        description="Column name to data type mapping"
    )
    created_at: datetime = Field(
        default_factory=datetime.now,
        description="When this version was created"
    )


class StepHistoryEntry(BaseModel):
    """Record of a completed step for revert capability"""

    step_number: int = Field(..., description="Step number in the workflow")
    description: str = Field(..., description="Human-readable step description")
    sql_query: Optional[str] = Field(None, description="SQL query executed in this step")
    version_snapshot: Dict[str, FileVersionMetadata] = Field(
        ...,
        description="Snapshot of current versions for all files at this step"
    )
    timestamp: datetime = Field(
        default_factory=datetime.now,
        description="When this step was completed"
    )


class TalkToDataState(BaseModel):
    """Complete state for incremental execution mode

    This state is stored in tool_context.state["talk_to_data_state"] and
    persists across chat turns via ADK SessionService.
    """

    # Mode control
    execution_mode: Literal["standard", "incremental"] = Field(
        "standard",
        description="Current execution mode"
    )
    session_id: str = Field(..., description="Unique session identifier")
    user_id: str = Field(..., description="User who owns this session")
    project_id: str = Field(..., description="Project this session belongs to")

    # Version tracking per file
    file_versions: Dict[str, Dict[str, FileVersionMetadata]] = Field(
        default_factory=dict,
        description="File ID -> {'current': metadata, 'candidate': metadata}"
    )

    # Step tracking
    step_number: int = Field(0, description="Current step number (0-based)")
    pending_step_description: Optional[str] = Field(
        None,
        description="Description of the step user is currently reviewing"
    )
    can_revert: bool = Field(
        False,
        description="Whether user can revert to previous steps"
    )
    step_history: List[StepHistoryEntry] = Field(
        default_factory=list,
        description="History of completed steps for revert capability"
    )

    # Planned workflow
    planned_steps: List[str] = Field(
        default_factory=list,
        description="List of planned step descriptions"
    )
    completed_steps: List[str] = Field(
        default_factory=list,
        description="List of completed step descriptions"
    )

    # Status
    awaiting_confirmation: bool = Field(
        False,
        description="Whether system is waiting for user to confirm/reject candidate"
    )
    last_updated: datetime = Field(
        default_factory=datetime.now,
        description="Last time state was modified"
    )

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }
