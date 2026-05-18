"""
ETL Controller

This module contains the ETL controller.
"""
from typing import Any
from fastapi import APIRouter, HTTPException, Body, Header, Depends
from app.schemas.response import V2SuccessResponse
import logging
from app.agents.user_buddy.user_buddy_master_tool import user_buddy_master_tool
from app.services.user_buddy_intent import detect_and_set_user_buddy_intent
from app.services.dependencies import get_project_service
from app.services.project_service import ProjectService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/etl", tags=["etl"])

@router.post("/master-agent", response_model=V2SuccessResponse[Any])
async def user_buddy_agent(
    user_id: str = Header(..., alias="X-User-Id"),
    user_msg: str = Body(..., description="User message/instruction for ETL operations"),
    project_id: str = Header(..., alias="X-Project-Id"),
    request_message_id: str = Header(None, alias="X-Message-Id"),
    user_id_int: int = Header(None, alias="X-User-Id-Int"),
    chat_id_int: int = Header(None, alias="X-Chat-Id-Int"),
    group_id_int: int = Header(0, alias="X-Group-Id-Int"),
    group_level_id_int: int = Header(0, alias="X-Group-Level-Id-Int"),
    project_service: ProjectService = Depends(get_project_service),
):
    """
    User Buddy Agent endpoint for handling user communication and ETL operations.
    
    This endpoint serves as the primary interface between users and the ETL system.
    It handles user communication and coordinates with the ETL Coordinator agent.
    """
    try:        
        await project_service.ensure_project_exists(project_id=project_id, user_id=user_id)

        # Detect intent/complexity and store in ContextVar before running UserBuddy
        await detect_and_set_user_buddy_intent(
            user_msg=user_msg,
            user_id=user_id,
            run_id=project_id,
        )
        logger.info("[Intent Module] Detected the intent before the user buddy master tool")

        # Call the User Buddy master tool with all available context
        result = await user_buddy_master_tool(
            user_id=user_id,
            project_id=project_id,
            user_msg=user_msg,
            user_id_int=user_id_int,
            chat_id_int=chat_id_int,
            group_id_int=group_id_int,
            group_level_id_int=group_level_id_int,
            request_message_id=request_message_id
        )
        
        response = {
            "status": "initiated",
            "message": "User Buddy task initiated successfully. Processing your request...",
            "result": result
        }
        
        return V2SuccessResponse[Any](
            is_error=False,
            data=response
        )
        
    except Exception as e:
        logger.error(f"User Buddy Agent error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
