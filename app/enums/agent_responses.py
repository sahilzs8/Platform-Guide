"""
Agent response type enumerations.

This module defines the different types of responses that AI agents can return,
including task completion results and chat-based responses requiring clarification.
"""

from enum import Enum

class AgentResponseType(str, Enum):
    """Enum for agent response types"""
    TASK_RESULT = "task_result"
    CHAT_RESULT = "chat_result"
