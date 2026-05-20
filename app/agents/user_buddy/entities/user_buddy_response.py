"""
Creo Agent Response Models

This module contains the structured response model for Creo.
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator


class UserBuddyResponse(BaseModel):
    """
    Structured response model for Creo.

    Only message_to_user is required as the main response to user's request.
    """

    message_to_user: str = Field(..., description="Message to user - required field")
    status: Optional[str] = Field(None, description="Status of the task: success | awaiting_input | failed | error - optional")
    task_breakdown: Optional[List[str]] = Field(None, description="Breakdown of tasks performed - optional")
    task_summary: Optional[str] = Field(None, description="Summary of completed tasks - optional")
    questions_to_user: Optional[List[str]] = Field(None, description="Questions that need user input - optional")
    analysis_result: Optional[Dict[str, Any]] = Field(
        None,
        description="Reserved for future structured platform analysis payloads.",
    )
    visualizations: Optional[List[Dict[str, Any]]] = Field(
        default_factory=list,
        description="List of visualization payloads when a tool returns charts outside of analysis_result",
    )
    recon_completed: Optional[bool] = Field(
        None,
        description="Legacy field; not used by Creo's platform-guide flow.",
    )
    output_files: Optional[List[Dict[str, Any]]] = Field(
        default_factory=list,
        description="Reserved for future generated platform artifacts.",
    )
    navigation_steps: Optional[List[Dict[str, Any]]] = Field(
        default_factory=list,
        description="Ordered navigation steps guiding the user to a platform location or setup flow",
    )
    related_topics: Optional[List[str]] = Field(
        default_factory=list,
        description="Related platform topics or features the user may find useful next",
    )

    @field_validator('message_to_user', 'task_summary', mode='before')
    @classmethod
    def normalize_escaped_whitespace(cls, v):
        """Replace literal \\n / \\t with actual newline / tab characters.

        Smaller models (e.g. Haiku) sometimes double-escape newlines in JSON
        strings, producing literal backslash-n instead of real newlines.
        """
        if isinstance(v, str):
            return v.replace('\\n', '\n').replace('\\t', '\t')
        return v