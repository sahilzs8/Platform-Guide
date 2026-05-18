"""
User Buddy Master Tool

Wraps the User Buddy agent with the User Buddy plugin and exposes
a single async entry-point for callers.
"""

from app.services.logging_service import get_logger
from app.services.llm_logger import log_llm_input, log_llm_output
from typing import Dict, Any, Optional
from app.agents.user_buddy.main import UserBuddyRunner
from app.agents.user_buddy.user_buddy_plugins.user_buddy_plugin import UserBuddyPlugin
import uuid

logger = get_logger(__name__)


async def user_buddy_master_tool(
    user_id: str,
    project_id: str,
    user_msg: str,
    group_id: str = "0",
    group_level_id: str = "500",
    user_id_int: Optional[int] = None,
    chat_id_int: Optional[int] = None,
    group_id_int: int = 0,
    group_level_id_int: int = 0,
    request_message_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Run the User Buddy agent and return a structured response dict.

    Args:
        user_id: User identifier
        project_id: Project identifier
        user_msg: User message / question
        group_id: Group identifier (string)
        group_level_id: Group level identifier (string)
        user_id_int: User ID as integer (optional)
        chat_id_int: Chat ID as integer (optional)
        group_id_int: Group ID as integer
        group_level_id_int: Group level ID as integer
        request_message_id: Caller-supplied message ID (generated if omitted)

    Returns:
        Dict with keys: user_id, project_id, user_msg, message_to_user,
        status, task_breakdown, task_summary, questions_to_user
    """
    try:
        if not request_message_id:
            request_message_id = str(uuid.uuid4())

        logger.info(
            f"[UserBuddy] Master tool called — user={user_id}, project={project_id}, "
            f"request_message_id={request_message_id}"
        )
        log_llm_input({"user_id": user_id, "project_id": project_id, "user_request": user_msg}, "User Buddy Master Tool")

        user_buddy_plugin = UserBuddyPlugin(
            user_id=user_id,
            project_id=project_id,
            group_id=group_id,
            group_level_id=group_level_id,
            user_id_int=user_id_int,
            chat_id_int=chat_id_int,
            group_id_int=group_id_int,
            group_level_id_int=group_level_id_int,
            request_message_id=request_message_id,
        )

        user_buddy_runner = UserBuddyRunner(
            user_id=user_id,
            plugins=[user_buddy_plugin],
            project_id=project_id,
        )

        input_data = {
            "user_id": user_id,
            "project_id": project_id,
            "user_request": user_msg,
        }

        user_buddy_result = await user_buddy_runner.user_buddy(
            input_data=input_data,
            session_id=project_id,
        )

        if user_buddy_result and user_buddy_result.agent_response:
            response = user_buddy_result.agent_response
            log_llm_output(response.message_to_user, "User Buddy Agent Response")
            logger.info(f"[UserBuddy] Completed successfully for user={user_id}")
            return {
                "user_id": user_id,
                "project_id": project_id,
                "user_msg": user_msg,
                "message_to_user": response.message_to_user,
                "status": response.status,
                "task_breakdown": response.task_breakdown,
                "task_summary": response.task_summary,
                "questions_to_user": response.questions_to_user,
            }

        logger.warning(f"[UserBuddy] Agent returned no result for user={user_id}")
        return {
            "user_id": user_id,
            "project_id": project_id,
            "user_msg": user_msg,
            "message_to_user": "I couldn't process your request. Please try again.",
            "status": "failed",
            "task_breakdown": [],
            "task_summary": "No result returned from agent.",
            "questions_to_user": [],
        }

    except Exception as e:
        logger.error(f"[UserBuddy] Master tool error: {str(e)}", exc_info=True)
        return {
            "user_id": user_id,
            "project_id": project_id,
            "user_msg": user_msg,
            "message_to_user": f"User Buddy operation failed: {str(e)}",
            "status": "error",
            "task_breakdown": [],
            "task_summary": f"Error: {str(e)}",
            "questions_to_user": [],
        }
