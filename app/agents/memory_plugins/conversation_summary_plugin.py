"""
Conversation Summary Plugin for Managing Rolling Summaries

This plugin maintains rolling conversation summaries to help agents remember
context across long conversations. It works alongside MemoryPlugin to provide
both detailed memory retrieval and high-level conversational context.

Key Features:
- Injects conversation summaries before agent processing
- Generates updated summaries asynchronously after each message
- Stores summaries in Redis for fast retrieval
- Applies to multi-turn agents: UserBuddy, ReconciliationCoordinator, DataAnalystAgent
"""

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.plugins.base_plugin import BasePlugin
from google.genai.types import Content, Part
from typing import Any
from app.services.logging_service import get_logger
from app.services.conversation_summary_service import ConversationSummaryService
from app.services.llm_logger import log_memory_retrieval
from app.tasks.summary_generation_tasks import generate_conversation_summary_task

logger = get_logger(__name__)


class ConversationSummaryPlugin(BasePlugin):
    """
    Plugin for managing rolling conversation summaries across agent turns.

    This plugin:
    1. Retrieves existing summaries before model invocation (before_model_callback)
    2. Queues summary generation tasks after model responses (after_model_callback)
    3. Provides high-level context to complement detailed memory retrieval
    """

    # Agents that benefit from conversation summaries (multi-turn only)
    SUMMARY_ENABLED_AGENTS = {
        "UserBuddy",
        "ReconciliationCoordinator",
        "DataAnalystAgent"
    }

    def __init__(self, user_id: str, project_id: str) -> None:
        """
        Initialize the conversation summary plugin.

        Args:
            user_id: Required user identity
            project_id: Required project/conversation identity
        """
        super().__init__(name="conversation_summary_plugin")
        self.user_id = user_id
        self.project_id = project_id
        self.summary_service = ConversationSummaryService()

        logger.info(
            f"[Summary Plugin] Initialized for user: {self.user_id}, "
            f"project: {self.project_id}"
        )

    async def before_model_callback(
        self, *, callback_context: CallbackContext, llm_request: LlmRequest
    ) -> None:
        """
        Retrieve and inject conversation summary before model execution.

        This provides agents with high-level context about the conversation
        history without overwhelming the context window.
        """
        try:
            agent_name = callback_context.agent_name

            # Only inject summaries for multi-turn agents
            if agent_name not in self.SUMMARY_ENABLED_AGENTS:
                logger.debug(
                    f"[Summary Plugin] Skipping summary injection for {agent_name} "
                    "(not a multi-turn agent)"
                )
                return

            logger.info(
                f"[Summary Plugin] Retrieving summary for {agent_name} - "
                f"user: {self.user_id}, project: {self.project_id}"
            )

            # Retrieve summary from Redis
            summary = await self.summary_service.get_summary(
                user_id=self.user_id,
                project_id=self.project_id
            )

            if summary:
                # Inject summary into LLM request
                summary_content = Content(
                    role="user",
                    parts=[Part(
                        text=f"=== CONVERSATION SUMMARY ===\n{summary}\n"
                             f"=== END SUMMARY ===\n\n"
                             f"Use the summary above to maintain context from previous conversation turns. "
                             f"The summary is automatically updated after each message."
                    )]
                )

                # Add summary to the beginning of the request for maximum context priority
                llm_request.contents.insert(0, summary_content)

                log_memory_retrieval(
                    f"Conversation summary (length={len(summary)} chars) injected for {agent_name}",
                    agent_name=agent_name
                )

                logger.info(
                    f"[Summary Plugin] ✓ Injected summary for {agent_name} "
                    f"({len(summary)} chars)"
                )
            else:
                logger.info(
                    f"[Summary Plugin] No existing summary found for {agent_name} "
                    "(first message in conversation)"
                )

        except Exception as e:
            logger.error(
                f"[Summary Plugin] Error in before_model_callback: {str(e)}",
                exc_info=True
            )

    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: Any
    ) -> None:
        """
        Queue summary generation task after model response.

        This asynchronously generates an updated summary incorporating
        the latest user message and agent response.
        """
        try:
            agent_name = callback_context.agent_name

            # Only generate summaries for multi-turn agents
            if agent_name not in self.SUMMARY_ENABLED_AGENTS:
                logger.debug(
                    f"[Summary Plugin] Skipping summary generation for {agent_name} "
                    "(not a multi-turn agent)"
                )
                return

            logger.info(
                f"[Summary Plugin] Queueing summary generation for {agent_name} - "
                f"user: {self.user_id}, project: {self.project_id}"
            )

            # Extract user message from callback context
            user_message = self._extract_user_message(callback_context)

            # Extract agent response from LLM response
            agent_response = self._extract_agent_response(llm_response)

            # DEBUG: Log extraction results
            logger.debug(
                f"[Summary Plugin] Extraction results - "
                f"user_message length: {len(user_message) if user_message else 0}, "
                f"agent_response length: {len(agent_response) if agent_response else 0}, "
                f"has user_content: {hasattr(callback_context, 'user_content')}"
            )

            if not user_message or not agent_response:
                logger.warning(
                    f"[Summary Plugin] Cannot generate summary - missing messages. "
                    f"user_message: {bool(user_message)}, agent_response: {bool(agent_response)}"
                )
                return

            # Queue async summary generation task via Taskiq
            task = await generate_conversation_summary_task.kicker().with_labels(
                agent=agent_name,
                user_id=self.user_id,
                project_id=self.project_id
            ).kiq(
                user_id=self.user_id,
                project_id=self.project_id,
                user_message=user_message,
                agent_response=agent_response,
                agent_name=agent_name
            )

            logger.info(
                f"[Summary Plugin] ✓ Queued summary generation for {agent_name} - "
                f"Task ID: {task.task_id}"
            )

        except Exception as e:
            logger.error(
                f"[Summary Plugin] Error in after_model_callback: {str(e)}",
                exc_info=True
            )

    def _extract_user_message(self, callback_context: CallbackContext) -> str:
        """
        Extract user message from callback context.

        Args:
            callback_context: Callback context with request information

        Returns:
            User message text or empty string
        """
        try:
            # Extract from user_content (the correct ADK property)
            if hasattr(callback_context, 'user_content') and callback_context.user_content:
                content = callback_context.user_content

                # Extract text from Content object
                if hasattr(content, 'parts') and content.parts:
                    # Combine all text parts
                    text_parts = []
                    for part in content.parts:
                        if hasattr(part, 'text') and part.text:
                            text_parts.append(str(part.text))

                    if text_parts:
                        return "\n".join(text_parts)

                # Fallback: convert entire content to string
                return str(content)

            logger.debug("[Summary Plugin] Could not extract user message from callback context")
            return ""

        except Exception as e:
            logger.error(f"[Summary Plugin] Error extracting user message: {e}", exc_info=True)
            return ""

    def _extract_agent_response(self, llm_response: Any) -> str:
        """
        Extract agent response from LLM response.

        Args:
            llm_response: LLM response object

        Returns:
            Agent response text or empty string
        """
        try:
            # Try different response formats
            if hasattr(llm_response, 'contents'):
                # Extract text from contents
                contents = llm_response.contents
                if contents:
                    parts = contents[0].parts if hasattr(contents[0], 'parts') else []
                    if parts:
                        return str(parts[0].text)
                return str(contents)

            elif hasattr(llm_response, 'text'):
                return llm_response.text

            else:
                return str(llm_response)[:5000]  # Limit size

        except Exception as e:
            logger.error(f"[Summary Plugin] Error extracting agent response: {e}")
            return ""

    async def close(self):
        """Close resources when plugin is destroyed."""
        try:
            await self.summary_service.close()
            logger.info("[Summary Plugin] Resources closed successfully")
        except Exception as e:
            logger.error(f"[Summary Plugin] Error closing resources: {e}")
