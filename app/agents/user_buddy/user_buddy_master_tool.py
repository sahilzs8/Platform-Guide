"""
User Buddy Master Tool

This module contains the main User Buddy master tool function that wraps the User Buddy agent
with User Buddy plugin functionality for handling user communication and file management.
"""

from app.services.logging_service import get_logger
from typing import Dict, Any, Optional
from app.agents.user_buddy.main import UserBuddyRunner
from app.agents.user_buddy.user_buddy_plugins.user_buddy_plugin import UserBuddyPlugin
from app.agents.memory_plugins.memory_plugin import MemoryPlugin
from app.agents.memory_plugins.conversation_summary_plugin import ConversationSummaryPlugin
from app.agents.memory_plugins.hindsight_plugin import HindsightPlugin
from app.agents.user_buddy.analysis_result_state import (
    get_request_cost_for_request,
    merge_request_cost_for_request,
)
from app.utils.llm_cost import empty_cost_summary
import json
import uuid

logger = get_logger(__name__)


async def user_buddy_master_tool(
    user_id: str,
    project_id: str,
    user_msg: str,
    group_id: str = "0",
    group_level_id: str = "500",
    request_message_id: str = None
) -> Dict[str, Any]:
    """
    User Buddy Master Tool function that wraps the User Buddy agent with User Buddy plugin.
    """
    try:
        if not request_message_id or not str(request_message_id).strip():
            request_message_id = str(uuid.uuid4())

        logger.info(f"User Buddy Master Tool called - User: {user_id}, Project: {project_id}")
        logger.info(f"User message: {user_msg}")

        session_state = None

        user_buddy_plugin = UserBuddyPlugin(
            user_id=user_id,
            project_id=project_id,
            group_id=group_id,
            group_level_id=group_level_id,
            request_message_id=request_message_id
        )
        conversation_summary_plugin = ConversationSummaryPlugin(user_id=user_id, project_id=project_id)
        memory_plugin = MemoryPlugin(user_id=user_id, project_id=project_id)
        hindsight_plugin = HindsightPlugin(user_id=user_id, project_id=project_id, reflect_interval=5)

        logger.info(f"Created User Buddy, ConversationSummary, Memory, and Hindsight plugins for user {user_id}")

        user_buddy_runner = UserBuddyRunner(
            user_id=user_id,
            plugins=[user_buddy_plugin, conversation_summary_plugin, memory_plugin, hindsight_plugin],
            project_id=project_id
        )
        logger.info("Created User Buddy agent runner")

        input_data = {
            "user_id": user_id,
            "project_id": project_id,
            "user_request": user_msg
        }

        user_buddy_result = await user_buddy_runner.user_buddy(
            input_data=input_data,
            session_id=project_id
        )

        try:
            session = await user_buddy_runner.get_or_create_session(user_id, project_id)
            session_state = session.state if session and hasattr(session, "state") else None
            if session_state is not None and hasattr(session_state, "__setitem__"):
                merge_request_cost_for_request(
                    state=session_state,
                    request_message_id=request_message_id,
                    incremental_cost_summary=getattr(user_buddy_runner, "last_run_cost_summary", None),
                )
            else:
                get_request_cost_for_request(
                    state=session_state,
                    request_message_id=request_message_id,
                )
        except Exception as cost_error:
            logger.warning(f"[UserBuddy] Failed to resolve request cost: {cost_error}")
            empty_cost_summary()

        if user_buddy_result and user_buddy_result.agent_response:
            logger.info(f"User Buddy agent completed successfully for user ID {user_id}")

            response = user_buddy_result.agent_response
            analysis_result = response.analysis_result
            visualizations = response.visualizations

            if isinstance(analysis_result, str):
                try:
                    analysis_result = json.loads(analysis_result)
                except json.JSONDecodeError:
                    logger.warning("Failed to parse analysis_result string as JSON")

            if isinstance(visualizations, str):
                try:
                    visualizations = json.loads(visualizations)
                except json.JSONDecodeError:
                    logger.warning("Failed to parse visualizations string as JSON")

            result = {
                "user_id": user_id,
                "project_id": project_id,
                "user_msg": user_msg,
                "message_to_user": response.message_to_user,
                "status": response.status,
                "task_breakdown": response.task_breakdown,
                "task_summary": response.task_summary,
                "questions_to_user": response.questions_to_user,
                "analysis_result": analysis_result,
                "visualizations": visualizations,
                "recon_completed": response.recon_completed,
                "output_files": response.output_files,
                "navigation_steps": response.navigation_steps,
                "related_topics": response.related_topics,
            }
        else:
            logger.warning(f"User Buddy agent returned no result for user {user_id}")
            result = {
                "user_id": user_id,
                "project_id": project_id,
                "user_msg": user_msg,
                "message_to_user": "User Buddy operation failed - no result from agent",
                "status": "failed",
                "task_breakdown": [],
                "task_summary": "User Buddy operation failed - no result from agent",
                "questions_to_user": ["No response received from User Buddy agent"]
            }

        logger.info(f"User Buddy Master Tool completed for user {user_id}")
        return result

    except Exception as e:
        logger.error(f"User Buddy Master Tool error: {str(e)}", exc_info=True)
        return {
            "user_id": user_id,
            "project_id": project_id,
            "user_msg": user_msg,
            "message_to_user": f"User Buddy operation failed: {str(e)}",
            "status": "error",
            "task_breakdown": [],
            "task_summary": f"User Buddy operation failed: {str(e)}",
            "questions_to_user": [f"Error details: {str(e)}"]
        }
