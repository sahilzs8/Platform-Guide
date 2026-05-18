from typing import Generic, TypeVar, Optional, Any
from pydantic import BaseModel
from enum import Enum


T = TypeVar('T')

class V2SuccessResponse(BaseModel, Generic[T]):
    is_error: bool = False
    data: T
    
class V2ErrorResponse(BaseModel):
    is_error: bool = True
    status_code: int
    message: str
    error_code: Optional[int] = None

class ResponseType(str, Enum):
    """Enum for unified chat response types"""
    CHAT_RESPONSE = "chat_response"
    TASK_RESULT = "task_result"
    ERROR = "error"


class TaskType(str, Enum):
    """Enum for task types"""
    HEADER_IDENTIFICATION = "header_identification"
    TRANSFORMATION = "transformation"
    RECON = "recon"


class UnifiedChatResponse(BaseModel):
    """Unified response format for chat and task interactions"""
    response_type: ResponseType
    task_type: TaskType
    
    # Chat response (simple string message)
    chat_response: Optional[str] = None
    
    # Task execution results (flexible any type)
    task_result: Optional[Any] = None
    
    # Error handling (simple message)
    error: Optional[str] = None