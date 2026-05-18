from typing import Generic, TypeVar, Optional
from pydantic import BaseModel
from app.enums.agent_responses import AgentResponseType


T = TypeVar('T')


class AgentResponse(BaseModel, Generic[T]):
    """Common agent response format for all agents"""
    agent_response_type: AgentResponseType
    agent_response: T
    header_config_id: Optional[str] = None  # Set by header identifier when config is saved (TASK_RESULT)
    schema_config_id: Optional[str] = None  # Set by schema identifier when config is saved (TASK_RESULT)
    transformation_config_id: Optional[str] = None  # Set by derived column generator when config is saved (TASK_RESULT)
