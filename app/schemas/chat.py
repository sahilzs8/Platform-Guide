"""
Chat Service Schemas

Request and response schemas for the chat service API.
"""
from typing import List
from pydantic import BaseModel, Field


class Attachment(BaseModel):
    """File attachment with S3 path and filename"""
    s3_path: str = Field(..., description="S3 storage path for the file")
    filename: str = Field(..., description="Original filename")


class ChatMessageRequest(BaseModel):
    """LLM Request Contract from Chat Service"""
    message: str = Field(..., description="User message")
    attachments: List[Attachment] = Field(default=[], description="List of file attachments")
    user_id: int = Field(..., description="User identifier")
    group_id: int = Field(..., description="Group identifier")
    group_level_id: int = Field(..., description="Group level identifier")
    chat_id: int = Field(..., description="Chat session identifier")
    message_id: str = Field(..., description="Message identifier")

    class Config:
        json_schema_extra = {
            "example": {
                "message": "Analyze the sales data from Q1",
                "attachments": [
                    {"s3_path": "ai_self_serv/group/user/file.csv", "filename": "sales.csv"},
                    {"s3_path": "ai_self_serv/group/user/data.xlsx", "filename": "data.xlsx"}
                ],
                "user_id": 1001,
                "group_id": 10,
                "group_level_id": 5,
                "chat_id": 500,
                "message_id": "msg-12345"
            }
        }


class AcknowledgmentResponse(BaseModel):
    """Simple acknowledgment response for chat message API"""
    success: bool = True
    message: str = "Message received and processing initiated"
