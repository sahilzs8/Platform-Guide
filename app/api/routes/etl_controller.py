from fastapi import APIRouter, Header, Body
from typing import Optional
from app.agents.user_buddy.main import UserBuddyRunner
from app.services.logging_service import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/etl", tags=["etl"])


@router.post("/master-agent")
async def user_buddy_agent(
    user_id: str = Header(..., alias="X-User-Id"),
    project_id: str = Header(..., alias="X-Project-Id"),
    user_msg: str = Body(...),
    request_message_id: Optional[str] = Header(None, alias="X-Message-Id"),
):
    try:
        runner = UserBuddyRunner(user_id=user_id, project_id=project_id)
        input_data = {
            "user_id": user_id,
            "project_id": project_id,
            "user_request": user_msg,
        }
        agent_response = await runner.user_buddy(input_data, session_id=project_id)

        if agent_response is None or agent_response.agent_response is None:
            result = {
                "message_to_user": "I couldn't process your request. Please try again.",
                "status": "failed",
                "task_breakdown": [],
                "task_summary": "Agent returned no response",
                "questions_to_user": [],
                "analysis_result": None,
                "visualizations": [],
            }
        else:
            result = agent_response.agent_response.model_dump()

        return {
            "is_error": False,
            "data": {
                "status": "initiated",
                "message": "User Buddy task initiated successfully.",
                "result": result,
            },
        }

    except Exception as e:
        logger.error(f"User Buddy Agent error: {str(e)}", exc_info=True)
        return {
            "is_error": False,
            "data": {
                "status": "error",
                "message": "User Buddy task failed",
                "result": {
                    "message_to_user": f"An error occurred: {str(e)}",
                    "status": "error",
                    "task_breakdown": [],
                    "task_summary": str(e),
                    "questions_to_user": [],
                    "analysis_result": None,
                    "visualizations": [],
                },
            },
        }
