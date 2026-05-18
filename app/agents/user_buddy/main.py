"""
User Buddy Agent Runner

This module contains the main runner for the User Buddy agent that sits on top
of the Coordinator agent and handles user communication.
"""

from copy import deepcopy
from app.agents.base import BaseAgentRunner
from app.agents.base.base_agent_runner import TOKEN_BUDGET_EXCEEDED_KEY
from app.agents.base.context_blocks import build_runtime_context
from app.agents.base.plugins.tool_rate_limit_plugin import ToolRateLimitPlugin
from app.agents.user_buddy.agent import get_user_buddy_agent
from app.agents.user_buddy.entities.user_buddy_response import UserBuddyResponse
from app.agents.base.entities import AgentResponse
from app.enums.agent_responses import AgentResponseType
from typing import Dict, Any, List, Optional
from google.adk.plugins.base_plugin import BasePlugin
import json
import re
from app.services.logging_service import get_logger
from app.agents.user_buddy.analysis_result_state import (
    get_last_sql_result_for_request,
    get_last_visualization_result_for_request,
)
def parse_json_object(text: str):
    """Extract first JSON object from potentially noisy model output."""
    import re as _re
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        pass
    match = _re.search(r'\{.*\}', text, _re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except (json.JSONDecodeError, TypeError):
            pass
    return None

logger = get_logger(__name__)


class UserBuddyRunner(BaseAgentRunner):
    """
    User Buddy agent runner that sits on top of the Coordinator agent.
    
    This runner handles user communication and manages file information that was
    previously handled by the ETL plugin.
    """
    
    def __init__(self, user_id: str = "default_user", project_id: str = "default_project_id", plugins: Optional[List[BasePlugin]] = None):
        rate_limit_plugin = ToolRateLimitPlugin(excluded_tool_names=[])
        all_plugins = [rate_limit_plugin]
        if plugins:
            all_plugins.extend(plugins)
        super().__init__(
            app_name="User Buddy",
            user_id=user_id,
            plugins=all_plugins,
            enable_tool_rate_limiting=False,
            max_total_tokens=2_000_000,
        )
        self.user_id = user_id
        self.project_id = project_id
        self._agent = get_user_buddy_agent()
    
    @property
    def agent(self):
        return self._agent
    
    async def prepare_user_input(self, input_data: dict) -> List[str]:
        """
        Prepare input for the User Buddy agent as canonical runtime blocks.

        Emits the four canonical blocks (USER, GENERAL_INFO, TASK_INFO,
        INSTRUCTION) via ``build_runtime_context``. Empty blocks are omitted.

        GENERAL_INFO and TASK_INFO are intentionally empty at this layer:
        file_information is injected into session state by the User Buddy
        plugin callback and surfaces to the LLM through that path, not via
        runtime input assembled here.
        """
        logger.info(f"Input data from user buddy runner: {input_data}")

        def _fmt(value: Any) -> str:
            if isinstance(value, list):
                return ", ".join(map(str, value))
            return str(value)

        user_parts: List[str] = []
        for key, label in (("user_id", "User ID"), ("project_id", "Project ID")):
            if key in input_data:
                user_parts.append(f"{label}: {_fmt(input_data[key])}")

        user_request = input_data.get("user_request")
        instruction = (
            f"User Request: {_fmt(user_request)}" if user_request is not None else ""
        )

        llm_input = build_runtime_context(
            {
                "USER": "\n".join(user_parts),
                "INSTRUCTION": instruction,
            }
        )

        print("********** User Buddy LLM Input **********", llm_input)
        return llm_input

    @staticmethod
    def _sanitize_json_response(json_str: str) -> str:
        """Remove common LLM artifacts (e.g., // comments) that break strict JSON parsing."""
        # Strip full-line // comments
        sanitized = re.sub(r'^\s*//.*$', '', json_str, flags=re.MULTILINE)
        # Strip trailing inline // comments (after a JSON value token)
        sanitized = re.sub(r'(?<=["\d\]}\w])\s*//[^\n]*', '', sanitized)
        return sanitized.strip()

    def _parse_agent_response(self, json_str: str) -> Dict[str, Any]:
        """Parse agent response, retrying after sanitizing if needed."""
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            cleaned_json = self._sanitize_json_response(json_str)
            if cleaned_json == json_str:
                raise
            logger.warning(
                "[User Buddy Runner] Initial JSON parse failed; retrying after sanitizing agent response"
            )
            return json.loads(cleaned_json)

    @classmethod
    def _extract_workflow_data(cls, raw_response: str) -> Optional[Dict[str, Any]]:
        """Extract the outer User Buddy JSON object from noisy model output."""
        parsed = parse_json_object(raw_response)
        if isinstance(parsed, dict):
            return parsed

        cleaned_response = cls._sanitize_json_response(raw_response)
        if cleaned_response and cleaned_response != raw_response:
            parsed = parse_json_object(cleaned_response)
            if isinstance(parsed, dict):
                return parsed

        return None
    
    async def user_buddy(self, input_data: Dict[str, Any], session_id: str) -> AgentResponse[UserBuddyResponse]:
        """
        Handle user communication workflow using input data.

        The Agent will automatically:
        1. Save UserBuddyResponse to state via callbacks
        2. Communicate with ETL coordinator agent
        3. Return updated UserBuddyResponse with results

        Args:
            input_data: Dict containing user request data
            session_id: Session identifier

        Returns:
            AgentResponse[UserBuddyResponse]: Updated user buddy response with results,
            or None if the agent returns an empty or malformed response.

        Raises:
            Exception: On infrastructure/LLM errors (e.g. timeouts, connection failures).
        """
        try:
            session_id = self.project_id
            # Run the user buddy agent (callbacks will save UserBuddyResponse to state)
            raw_response = await self.run_agent(input_data, session_id)
            
            if not raw_response:
                return None

            # Check for token budget sentinel before any other parsing
            try:
                _sentinel = json.loads(raw_response)
                if isinstance(_sentinel, dict) and _sentinel.get(TOKEN_BUDGET_EXCEEDED_KEY):
                    logger.warning("[User Buddy Runner] Token budget (1.5M tokens) exceeded; returning graceful error to user")
                    error_response = UserBuddyResponse(
                        message_to_user=(
                            "I've used too many tokens on this request and had to stop to avoid runaway costs. "
                            "Please try breaking your request into smaller steps."
                        ),
                        status="failed",
                        task_breakdown=[],
                        task_summary="Token budget exceeded (2M token limit reached).",
                    )
                    return AgentResponse[UserBuddyResponse](
                        agent_response_type=AgentResponseType.CHAT_RESULT,
                        agent_response=error_response,
                    )
            except (json.JSONDecodeError, TypeError):
                pass

            session_state = None
            current_request_message_id = None
            last_sql = None
            last_viz = None
            try:
                session = await self.get_or_create_session(self.user_id, session_id)
                session_state = session.state if session and session.state else None
                current_request_message_id = (
                    session_state.get("request_message_id")
                    if session_state and hasattr(session_state, "get")
                    else None
                )
                last_sql = get_last_sql_result_for_request(
                    state=session_state,
                    request_message_id=current_request_message_id,
                )
                last_viz = get_last_visualization_result_for_request(
                    state=session_state,
                    request_message_id=current_request_message_id,
                )
            except Exception as e:
                logger.warning(f"[User Buddy Runner] Failed to load session state for fallbacks: {e}")

            workflow_data = self._extract_workflow_data(raw_response)
            if workflow_data is None:
                logger.error("[User Buddy Runner] Invalid JSON response from user buddy agent")
                question_lines = [
                    line.strip(" -*\t")
                    for line in raw_response.splitlines()
                    if line.strip().endswith("?")
                ]

                fallback_status = "failed"
                fallback_message = (
                    "I completed the work, but had trouble formatting the response. "
                    "The structured result is attached below."
                    if isinstance(last_sql, dict)
                    else "I had trouble formatting the response. Please retry if any details appear incomplete."
                )
                if isinstance(last_sql, dict) and isinstance(last_sql.get("status"), str):
                    fallback_status = last_sql.get("status") or fallback_status

                fallback_data = {
                    "message_to_user": fallback_message,
                    "status": fallback_status,
                    "task_breakdown": [],
                    "task_summary": fallback_message,
                    "questions_to_user": question_lines[:3],
                    "analysis_result": deepcopy(last_sql) if isinstance(last_sql, dict) else None,
                    "visualizations": (
                        deepcopy(last_viz.get("visualizations"))
                        if isinstance(last_viz, dict) and isinstance(last_viz.get("visualizations"), list)
                        else []
                    ),
                }
                validated_response = UserBuddyResponse(**fallback_data)
                logger.warning("[User Buddy Runner] Falling back to structured response without raw model text")
                status = validated_response.status or "failed"
                response_type = AgentResponseType.TASK_RESULT if status in {"completed", "success"} else AgentResponseType.CHAT_RESULT
                return AgentResponse[UserBuddyResponse](
                    agent_response_type=response_type,
                    agent_response=validated_response
                )

            validated_response = UserBuddyResponse(**workflow_data)

            # Authoritative override: always use request-scoped visualization tool output
            try:
                if (
                    isinstance(last_viz, dict)
                    and isinstance(last_viz.get("visualizations"), list)
                    and len(last_viz.get("visualizations") or []) > 0
                ):
                    validated_response.visualizations = deepcopy(last_viz.get("visualizations") or [])
                    logger.info(
                        "[User Buddy Runner] Applied visualization override from request-scoped "
                        "_last_visualization_result (count=%d request_message_id=%s)",
                        len(validated_response.visualizations or []),
                        current_request_message_id,
                    )
                elif (
                    session_state
                    and hasattr(session_state, "get")
                    and isinstance(session_state.get("_last_visualization_result"), dict)
                ):
                    logger.info(
                        "[User Buddy Runner] Skipped _last_visualization_result fallback due to "
                        "request_message_id mismatch or missing scope "
                        "(current_request_message_id=%s)",
                        current_request_message_id,
                    )
                else:
                    logger.info("[User Buddy Runner] No request-scoped visualization override found")
            except Exception as e:
                logger.warning(f"[User Buddy Runner] Failed to retrieve visualization override: {e}")

            # Always prefer authoritative request-scoped SQL output over any model-provided blob.
            try:
                if last_sql and isinstance(last_sql, dict):
                    validated_response.analysis_result = deepcopy(last_sql)
                    logger.info(
                        "[User Buddy Runner] Applied authoritative analysis_result override from "
                        "request-scoped _last_sql_result"
                    )
                elif (
                    session_state
                    and hasattr(session_state, "get")
                    and isinstance(session_state.get("_last_sql_result"), dict)
                ):
                    logger.info(
                        "[User Buddy Runner] Skipped _last_sql_result override due to "
                        "request_message_id mismatch or missing scope"
                    )
            except Exception as e:
                logger.warning(f"[User Buddy Runner] Failed to retrieve sql result override: {e}")

            # Determine response type based on status
            status = workflow_data.get("status") or validated_response.status or "completed"
            response_type = AgentResponseType.TASK_RESULT if status in {"completed", "success"} else AgentResponseType.CHAT_RESULT

            return AgentResponse[UserBuddyResponse](
                agent_response_type=response_type,
                agent_response=validated_response
            )
            
        except json.JSONDecodeError as e:
            logger.error(f"[User Buddy Runner] Invalid JSON response from user buddy agent: {str(e)}")
            return None
        except Exception as e:
            logger.error(f"[User Buddy Runner] Error in user buddy analysis: {str(e)}", exc_info=True)
            raise
