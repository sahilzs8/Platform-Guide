"""
Chat Controller

API endpoint for chat service to submit messages for LLM processing.
Sits between UI/Chat Service and ETL Master endpoint.

Flow:
1. Receive message from chat service
2. Acknowledge immediately with success response
3. Register any file attachments in the database
4. Trigger ETL master processing asynchronously in background
5. Backend team's SQS service will poll results by chat_id
"""
from typing import List
from uuid import uuid4
from fastapi import APIRouter, HTTPException, BackgroundTasks
import logging

from app.schemas.response import V2SuccessResponse
from app.schemas.chat import ChatMessageRequest, AcknowledgmentResponse, Attachment
from app.agents.user_buddy.user_buddy_master_tool import user_buddy_master_tool
from app.utils.llm_outage_utils import (
    is_llm_outage_exception,
    publish_failure_message,
    publish_llm_outage_message,
)
from app.services.user_buddy_intent import detect_and_set_user_buddy_intent
from app.enums.files import FileStatus
from app.repositories.dependencies import get_files_repository
from app.services.dependencies import get_project_service
from app.core.database import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


async def register_files_from_attachments(
    attachments: List[Attachment],
    user_id: str,
    project_id: str,
    group_id: str,
    group_level_id: str
) -> List[str]:
    """
    Register files from attachments in the database.

    Creates File records with UPLOADED status for each attachment,
    allowing the existing processing flow to work as before.

    Args:
        attachments: List of Attachment objects with s3_path and filename
        user_id: User identifier
        project_id: Project identifier (chat_id)
        group_id: Group identifier
        group_level_id: Group level identifier

    Returns:
        List of created file IDs
    """
    files_repo = get_files_repository()
    file_ids = []

    async with get_db() as db:
        for attachment in attachments:
            file_id = str(uuid4())
            file_data = {
                "id": file_id,
                "user_id": user_id,
                "project_id": project_id,
                "group_id": group_id,
                "group_level_id": group_level_id,
                "original_filename": attachment.filename,
                "storage_path": attachment.s3_path,
                "status": FileStatus.UPLOADED.value
            }
            await files_repo.create({"data": file_data}, db=db)
            file_ids.append(file_id)

    return file_ids


@router.post("/message", response_model=V2SuccessResponse[AcknowledgmentResponse])
async def receive_chat_message(
    request: ChatMessageRequest,
    background_tasks: BackgroundTasks,
):
    """
    Receive a message from the chat service.

    This endpoint:
    1. Validates the incoming message request
    2. Acknowledges immediately with a success response
    3. Initiates agent processing asynchronously in background

    The backend can then poll SQS by chat_id to receive processing results.

    Args:
        request: ChatMessageRequest containing message and context identifiers
        background_tasks: FastAPI background tasks for async processing

    Returns:
        V2SuccessResponse with acknowledgment confirming message was received
    """
    try:
        logger.info(
            f"Received chat message - chat_id: {request.chat_id}, "
            f"message_id: {request.message_id}, user_id: {request.user_id}"
        )

        # Add background task to process message via ETL master
        background_tasks.add_task(
            process_chat_message,
            request=request
        )

        logger.info(
            f"Message acknowledged and processing initiated - "
            f"chat_id: {request.chat_id}, message_id: {request.message_id}"
        )

        return V2SuccessResponse[AcknowledgmentResponse](
            is_error=False,
            data=AcknowledgmentResponse(
                success=True,
                message="Message received and processing initiated"
            )
        )

    except Exception as e:
        logger.error(f"Error acknowledging message: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to acknowledge message: {str(e)}"
        )


async def process_chat_message(request: ChatMessageRequest):
    """
    Background task to process the chat message via ETL master.

    This function:
    1. Registers any file attachments in the database
    2. Converts request fields to format expected by user_buddy_master_tool
    3. Calls the ETL master (user_buddy_master_tool)
    4. Results should be pushed to SQS by the backend team's implementation

    Args:
        request: The original ChatMessageRequest from the API
    """
    try:
        logger.info(
            f"Starting background processing - chat_id: {request.chat_id}, "
            f"message_id: {request.message_id}"
        )

        # Keep original integers for governance
        user_id_int = request.user_id
        chat_id_int = request.chat_id
        group_id_int = request.group_id
        group_level_id_int = request.group_level_id

        # Convert request fields to user_buddy_master_tool format
        # user_id and project_id are strings in the existing tool
        user_id_str = str(request.user_id)
        project_id_str = str(request.chat_id)
        group_id_str = str(request.group_id)
        group_level_id_str = str(request.group_level_id)

        # Ensure project exists (creates if doesn't exist)
        project_service = get_project_service()
        await project_service.ensure_project_exists(
            project_id=project_id_str,
            user_id=user_id_str
        )

        # Register files from attachments first (skip empty attachments)
        valid_attachments = [att for att in request.attachments if att.s3_path and att.filename]
        if valid_attachments:
            file_ids = await register_files_from_attachments(
                attachments=valid_attachments,
                user_id=user_id_str,
                project_id=project_id_str,
                group_id=group_id_str,
                group_level_id=group_level_id_str
            )
            logger.info(f"Registered {len(file_ids)} files from attachments: {file_ids}")

        # Detect intent/complexity and store in ContextVar before running UserBuddy
        await detect_and_set_user_buddy_intent(
            user_msg=request.message,
            user_id=user_id_str,
            run_id=project_id_str,
        )

        # Call ETL Master with both string and integer versions
        result = await user_buddy_master_tool(
            user_id=user_id_str,
            project_id=project_id_str,
            user_msg=request.message,
            group_id=group_id_str,
            group_level_id=group_level_id_str,
            # Integer versions for governance
            user_id_int=user_id_int,
            chat_id_int=chat_id_int,
            group_id_int=group_id_int,
            group_level_id_int=group_level_id_int,
            # Pass through request message_id to echo back in responses
            request_message_id=request.message_id
        )

        logger.info(
            f"ETL master processing completed - chat_id: {request.chat_id}, "
            f"message_id: {request.message_id}, status: {result.get('status', 'unknown')}"
        )

        # NOTE: SQS publishing is already implemented in user_buddy_master_tool via publish helpers
        # All response data (text, visualization, analysis_result, task_breakdown, questions)
        # are published to the governance:chat_service queue with proper MessageContent types
        # according to the backend contract.

    except Exception as e:
        logger.error(
            f"Error processing chat message - chat_id: {request.chat_id}, "
            f"message_id: {request.message_id}, error: {str(e)}"
        )

        is_llm_outage = is_llm_outage_exception(e)
        event_name = "LLM_OUTAGE" if is_llm_outage else "FAILURE"

        try:
            if is_llm_outage:
                await publish_llm_outage_message(
                    user_id_int=request.user_id,
                    chat_id_int=request.chat_id,
                    group_id_int=request.group_id,
                    group_level_id_int=request.group_level_id,
                    request_message_id=request.message_id,
                )
            else:
                await publish_failure_message(
                    user_id_int=request.user_id,
                    chat_id_int=request.chat_id,
                    group_id_int=request.group_id,
                    group_level_id_int=request.group_level_id,
                    error_message="Failed to process your message. Please try again or contact support.",
                    request_message_id=request.message_id,
                )
        except Exception as pub_error:
            logger.error(f"Failed to publish {event_name} from background task: {pub_error}")
