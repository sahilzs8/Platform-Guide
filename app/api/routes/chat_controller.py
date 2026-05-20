from fastapi import APIRouter
from pydantic import BaseModel, Field
from typing import List
from app.agents.user_buddy.main import UserBuddyRunner
from app.services.logging_service import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


class Attachment(BaseModel):
    s3_path: str = Field(..., description="S3 storage path for the file")
    filename: str = Field(..., description="Original filename")


class ChatMessageRequest(BaseModel):
    message: str = Field(..., description="User message")
    attachments: List[Attachment] = Field(default=[], description="List of file attachments")
    user_id: int = Field(..., description="User identifier")
    group_id: int = Field(..., description="Group identifier")
    group_level_id: int = Field(..., description="Group level identifier")
    chat_id: int = Field(..., description="Chat session identifier")
    message_id: str = Field(..., description="Message identifier")


@router.post("/message")
async def handle_chat_message(request: ChatMessageRequest):
    runner = UserBuddyRunner(
        user_id=str(request.user_id),
        project_id=str(request.chat_id),
    )
    input_data = {
        "user_id": str(request.user_id),
        "project_id": str(request.chat_id),
        "user_request": request.message,
    }
    result = await runner.user_buddy(input_data, session_id=str(request.chat_id))
    if result is None:
        return {"status": "failed", "message": "Agent returned no response"}
    return {
        "status": result.agent_response.status if result.agent_response else "failed",
        "message": result.agent_response.message_to_user if result.agent_response else "",
        "agent_response_type": result.agent_response_type.value if result.agent_response_type else None,
    }
