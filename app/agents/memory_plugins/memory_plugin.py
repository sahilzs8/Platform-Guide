"""
Memory Plugin for Agent Context Management

This plugin handles storing and retrieving memory context for agents that benefit
from multi-turn conversation history. Memory is used selectively to optimize
storage costs and retrieval performance.

AGENTS WITH MEMORY (multi-turn, contextual):
- UserBuddy: User conversations and requests (needs context across sessions)
- ReconciliationCoordinator: ETL workflow state (needs context for plan-confirm flows)
- DataAnalystAgent: Analysis conversations (needs context for iterative analysis)

AGENTS WITHOUT MEMORY (one-shot, stateless):
- sql_query_generator: Generates queries from scratch each time
- sql_query_reviewer: Reviews single query independently
- schema_identifier: Detects schema from file structure only
- header_identifier_reviewer_agent: Reviews headers independently
- derived_column_generator_reviewer_agent: Reviews derived columns independently

Flow:
User → UserBuddy → ETL/DataAnalyst → Sub-agents
"""

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools import ToolContext
from google.genai.types import Content, Part
from typing import Any, Optional
import json
import re
from app.services.logging_service import get_logger
from app.services.memory_service import MemoryService
from app.services.llm_logger import log_llm_output, log_memory_retrieval
from app.tasks.memory_storage_tasks import store_agent_memory_task, store_user_agent_memory_task

logger = get_logger(__name__)


class MemoryPlugin(BasePlugin):
    """Memory Plugin for storing and retrieving agent conversation context."""

    def __init__(self, user_id: str, project_id: str) -> None:
        """Initialize the memory plugin with user and project context.

        Args:
            user_id: Required user identity.
            project_id: Required project/run identity.
        """
        super().__init__(name="memory_plugin")
        self.user_id = user_id
        self.project_id = project_id
        self.memory_service = MemoryService()
        self._last_stored_user_input: Optional[str] = None  # dedup guard for before_tool_callback
        logger.info(f"[Memory Plugin] Initialized for user: {self.user_id}, project: {self.project_id}")

    async def before_model_callback(
        self, *, callback_context: CallbackContext, llm_request: LlmRequest
    ) -> None:
        """Retrieve conversation context from memory before model execution."""
        logger.info(f"[Memory Plugin] Before model callback started for user: {self.user_id}")

        try:
            agent_name = callback_context.agent_name
            logger.info(f"[Memory Plugin] Processing before model callback for agent: {agent_name}")

            # 1. UserBuddy: Store current user input + retrieve prior context
            if agent_name == "UserBuddy":
                await self._capture_userbuddy_input_from_request(llm_request)
                await self._retrieve_userbuddy_context(llm_request)

            # 2. DataAnalystAgent: Retrieve past DataAnalyst conversations for multi-turn flows
            elif agent_name == "DataAnalystAgent":
                await self._retrieve_data_analyst_context(llm_request)

            # 3. ReconciliationCoordinator: Retrieve past ETL Coordinator conversations for multi-turn flows
            elif agent_name == "ReconciliationCoordinator":
                await self._retrieve_etl_coordinator_context(llm_request)

            # 4. Sub-agents: REMOVED - one-shot agents don't benefit from memory
            # Previously tracked: header_identifier, schema_identifier, sql agents, recon reviewers
            # These agents now execute without historical context for optimal performance

            logger.info(f"[Memory Plugin] Before model callback completed for agent: {agent_name}")

        except Exception as e:
            logger.error(f"[Memory Plugin] Error in before_model_callback: {str(e)}")

    async def before_tool_callback(
        self, *, tool_context: ToolContext = None, **_kwargs
    ) -> None:
        """Capture and store UserBuddy's processing of user request."""
        logger.info(f"[Memory Plugin] Before tool callback started for user: {self.user_id}")

        try:
            if not tool_context:
                logger.debug("[Memory Plugin] No tool context available")
                return

            agent_name = getattr(tool_context, 'agent_name', None)
            agent_response = getattr(tool_context, 'user_content', None)

            if not agent_name or not agent_response:
                logger.debug("[Memory Plugin] No agent response or agent name in tool context")
                return

            # Store UserBuddy's input (fallback path). Primary path is before_model_callback.
            if agent_name == "UserBuddy":
                # In normal flow input is already captured in before_model_callback.
                # Keep this as a safety net if that callback path is bypassed.
                if self._last_stored_user_input is None:
                    user_text = self._extract_explicit_user_request(agent_response)
                    if user_text:
                        stored = await self._store_userbuddy_input(user_text)
                        if stored:
                            self._last_stored_user_input = user_text
                else:
                    logger.debug("[Memory Plugin] UserBuddy input already captured for current turn")

            # Store ETL's messages to sub-agents (for tracking parent→sub-agent communication)
            elif agent_name == "ReconciliationCoordinator":
                await self._store_etl_to_subagent(str(agent_response))

            # Store DataAnalyst's messages to sub-agents (for tracking parent→sub-agent communication)
            elif agent_name == "DataAnalystAgent":
                await self._store_data_analyst_to_subagent(str(agent_response))

            logger.info(f"[Memory Plugin] Before tool callback completed for agent: {agent_name}")

        except Exception as e:
            logger.error(f"[Memory Plugin] Error in before_tool_callback: {str(e)}")

    async def after_agent_callback(self, *, agent, callback_context: CallbackContext = None) -> None:
        """Store sub-agent responses after execution.

        NOTE: Memory storage is now disabled for all sub-agents as they are stateless
        and don't benefit from historical context. Only parent agents (UserBuddy,
        ReconciliationCoordinator, DataAnalystAgent) use memory for multi-turn flows.
        """
        agent_name = agent.name if hasattr(agent, 'name') else str(agent)
        logger.info(f"[Memory Plugin] Skipping memory storage for {agent_name} (optimization: sub-agents are stateless)")
        # Parent agents are handled in after_model_callback
        return

    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: Any
    ) -> None:
        """Store UserBuddy and ETL outputs after model execution."""
        logger.info(f"[Memory Plugin] After model callback started for user: {self.user_id}")

        try:
            agent_name = callback_context.agent_name
            logger.info(f"[Memory Plugin] Processing after model callback for agent: {agent_name}")
            log_llm_output(f"Agent: {agent_name} - Output_from_llm: {llm_response.contents if hasattr(llm_response, 'contents') else llm_response}")

            # Store UserBuddy's response (to user)
            if agent_name == "UserBuddy":
                await self._store_userbuddy_output(llm_response)
            # Store ETL's output
            elif agent_name == "ReconciliationCoordinator":
                await self._store_etl_output(llm_response)
            # Store DataAnalyst's output
            elif agent_name == "DataAnalystAgent":
                await self._store_data_analyst_output(llm_response)
            else:
                logger.debug(f"[Memory Plugin] Skipping memory storage for agent: {agent_name}")

            logger.info(f"[Memory Plugin] After model callback completed for agent: {agent_name}")

        except Exception as e:
            logger.error(f"[Memory Plugin] Error in after_model_callback: {str(e)}")

    # ==================== Retrieval Methods ====================

    async def _retrieve_userbuddy_context(self, llm_request: LlmRequest) -> None:
        """Retrieve past UserBuddy conversation history.

        Retrieves condensed messages; if none exist, a placeholder message is returned
        indicating that the condensed summary is empty.
        """
        previous_conversations = self.memory_service.get_agent_conversation(
            writer_agent_id="UserBuddy",
            user_id=self.user_id,
            run_id=self.project_id,
            top_k=10  # Fetch up to 10 condensed entries; returns placeholder when empty
        )
        logger.info(f"[Memory Plugin] Retrieved {len(previous_conversations)} UserBuddy conversations")

        if previous_conversations:
            context_text = self._format_conversation_context(previous_conversations)
            context_content = Content(
                role="user",
                parts=[Part(text=f"Previous User-UserBuddy conversation context:\n{context_text}")]
            )
            llm_request.contents.append(context_content)
            log_memory_retrieval(f"UserBuddy conversation context (Before model callback): {context_text}")

            logger.info("[Memory Plugin] Added UserBuddy conversation context to LLM request")
        else:
            logger.info("[Memory Plugin] No previous UserBuddy conversations found")

        # Inject last 5 raw conversation turns (user message + assistant response pairs)
        try:
            recent_turns = self.memory_service.get_recent_raw_turns(
                user_id=self.user_id,
                agent_id="UserBuddy",
                run_id=self.project_id,
                num_turns=5,
            )
            if recent_turns:
                turns_text = self._format_raw_turns(recent_turns)
                turns_content = Content(
                    role="user",
                    parts=[Part(text=f"Last {len(recent_turns)} conversation turns:\n{turns_text}")]
                )
                llm_request.contents.append(turns_content)
                logger.info(f"[Memory Plugin] Added {len(recent_turns)} raw conversation turns to LLM request")
            else:
                logger.info("[Memory Plugin] No raw conversation turns found")
        except Exception as e:
            logger.error(f"[Memory Plugin] Error retrieving raw conversation turns: {str(e)}")

    # REMOVED: _retrieve_subagent_context
    # Sub-agents (schema_identifier, header_identifier, sql agents, recon reviewers)
    # are now stateless and don't retrieve historical context. This reduces:
    # - Memory storage by ~29% (8,186 records)
    # - Embedding costs
    # - Query latency
    # Parent agents (UserBuddy, ReconciliationCoordinator, DataAnalystAgent) still
    # maintain conversation history for multi-turn workflows.

    async def _retrieve_data_analyst_context(self, llm_request: LlmRequest) -> None:
        """Retrieve past DataAnalyst conversation history for multi-turn flows.

        This enables the DataAnalyst agent to maintain context across multiple turns,
        which is critical for the plan-and-confirm workflow where:
        1. Turn 1: Agent presents a plan with status="in_progress"
        2. Turn 2: User confirms, agent needs context to resume execution
        """
        previous_conversations = self.memory_service.get_agent_conversation(
            writer_agent_id="DataAnalystAgent",
            user_id=self.user_id,
            run_id=self.project_id,
            top_k=5  # Retrieve last 5 turns for multi-turn context
        )
        logger.info(f"[Memory Plugin] Retrieved {len(previous_conversations)} DataAnalyst conversations")

        if previous_conversations:
            context_text = self._format_conversation_context(previous_conversations)
            context_content = Content(
                role="user",
                parts=[Part(text=f"Previous DataAnalyst conversation context:\n{context_text}")]
            )
            llm_request.contents.append(context_content)
            log_memory_retrieval(f"DataAnalyst conversation context (Before model callback): {context_text}")

            logger.info("[Memory Plugin] Added DataAnalyst conversation context to LLM request")
        else:
            logger.info("[Memory Plugin] No previous DataAnalyst conversations found")

    async def _retrieve_etl_coordinator_context(self, llm_request: LlmRequest) -> None:
        """Retrieve past ETL Coordinator conversation history for multi-turn flows.

        This enables the ReconciliationCoordinator agent to maintain context across multiple turns,
        which is critical for the plan-and-confirm workflow where:
        1. Turn 1: Agent presents a workflow plan with status="in_progress"
        2. Turn 2: User confirms, agent needs context to resume execution
        """
        previous_conversations = self.memory_service.get_agent_conversation(
            writer_agent_id="ReconciliationCoordinator",
            user_id=self.user_id,
            run_id=self.project_id,
            top_k=5  # Retrieve last 5 turns for multi-turn context
        )
        logger.info(f"[Memory Plugin] Retrieved {len(previous_conversations)} ReconciliationCoordinator conversations")

        if previous_conversations:
            context_text = self._format_conversation_context(previous_conversations)
            context_content = Content(
                role="user",
                parts=[Part(text=f"Previous ReconciliationCoordinator conversation context:\n{context_text}")]
            )
            llm_request.contents.append(context_content)
            log_memory_retrieval(f"ReconciliationCoordinator conversation context (Before model callback): {context_text}")

            logger.info("[Memory Plugin] Added ReconciliationCoordinator conversation context to LLM request")
        else:
            logger.info("[Memory Plugin] No previous ReconciliationCoordinator conversations found")

    # ==================== Storage Methods ====================

    async def _store_userbuddy_input(self, user_request: str) -> bool:
        """Store UserBuddy's input (user request) - NON-BLOCKING via Taskiq.

        Returns:
            True when queueing succeeds, False otherwise.
        """
        try:
            task = await store_user_agent_memory_task.kicker().with_labels(
                agent="UserBuddy",
                user_id=self.user_id,
                run_id=self.project_id
            ).kiq(
                text=user_request[:5000],  # Limit size
                user_id=self.user_id,
                agent_id="UserBuddy",
                role="user",
                run_id=self.project_id,
                extra_tags={"conversation_type": "user_request"}
            )
            logger.info(f"[Memory Plugin] ✓ Queued UserBuddy input storage - Task ID: {task.task_id}")
            return True
        except Exception as e:
            logger.error(f"[Memory Plugin] ✗ Failed to queue UserBuddy input: {str(e)}", exc_info=True)
            return False

    async def _store_userbuddy_output(self, llm_response: Any) -> None:
        """Store UserBuddy's output/response to user - NON-BLOCKING via Taskiq.

        Skips intermediate tool-calling responses (where the LLM is invoking
        a function). Only stores the final text response intended for the user.
        """
        # Skip intermediate tool-call responses — only store final text response
        if self._has_function_call_part(llm_response):
            logger.debug("[Memory Plugin] Skipping intermediate tool-call response storage for UserBuddy")
            return

        # Extract clean text only (no function_call repr artifacts)
        response_text = self._extract_text_from_response(llm_response)
        if not response_text:
            logger.debug("[Memory Plugin] No text content in UserBuddy response, skipping storage")
            return

        # Persist only the user-facing message to keep memory concise and stable.
        response_text = self._extract_message_to_user_text(response_text)
        if not response_text:
            logger.debug("[Memory Plugin] Empty message_to_user after extraction, skipping storage")
            return

        response_text = response_text[:5000]  # Limit size

        try:
            task = await store_user_agent_memory_task.kicker().with_labels(
                agent="UserBuddy",
                user_id=self.user_id
            ).kiq(
                text=response_text,
                user_id=self.user_id,
                agent_id="UserBuddy",
                role="assistant",
                run_id=self.project_id,
                extra_tags={"conversation_type": "userbuddy_response"}
            )
            # Final assistant response marks turn completion, allow next-turn user dedup.
            self._last_stored_user_input = None
            logger.info(f"[Memory Plugin] ✓ Queued UserBuddy output storage - Task ID: {task.task_id}")
        except Exception as e:
            logger.error(f"[Memory Plugin] ✗ Failed to queue UserBuddy output: {str(e)}", exc_info=True)

    async def _store_etl_output(self, llm_response: Any) -> None:
        """Store ETL's output/response - NON-BLOCKING via Taskiq."""
        # Get the agent's response from LLM output
        if hasattr(llm_response, 'contents'):
            response_text = str(llm_response.contents)
        elif hasattr(llm_response, 'text'):
            response_text = llm_response.text
        else:
            response_text = str(llm_response)

        response_text = response_text[:5000]  # Limit size

        try:
            task = await store_user_agent_memory_task.kicker().with_labels(
                agent="ReconciliationCoordinator",
                user_id=self.user_id
            ).kiq(
                text=response_text,
                user_id=self.user_id,
                agent_id="ReconciliationCoordinator",
                role="assistant",
                run_id=self.project_id,
                extra_tags={"conversation_type": "etl_output"}
            )
            logger.info(f"[Memory Plugin] ✓ Queued ETL output storage - Task ID: {task.task_id}")
        except Exception as e:
            logger.error(f"[Memory Plugin] ✗ Failed to queue ETL output: {str(e)}", exc_info=True)

    async def _store_etl_to_subagent(self, message: str) -> None:
        """Store ETL's messages to sub-agents - NON-BLOCKING via Taskiq.

        Note: While sub-agents don't retrieve this history, storing parent→sub-agent
        messages is useful for debugging, tracking communication flow, and potential
        future analytics.
        """
        await self._queue_memory_storage_task(
            text=message,
            agent_name="ReconciliationCoordinator",
            role="assistant",
            extra_tags={"conversation_type": "etl_to_subagent"}
        )
        logger.info("[Memory Plugin] ✓ Queued ETL to sub-agent message storage")

    async def _store_data_analyst_output(self, llm_response: Any) -> None:
        """Store DataAnalyst's output/response - NON-BLOCKING via Taskiq."""
        # Get the agent's response from LLM output
        if hasattr(llm_response, 'contents'):
            response_text = str(llm_response.contents)
        elif hasattr(llm_response, 'text'):
            response_text = llm_response.text
        else:
            response_text = str(llm_response)

        response_text = response_text[:5000]  # Limit size

        try:
            task = await store_user_agent_memory_task.kicker().with_labels(
                agent="DataAnalystAgent",
                user_id=self.user_id
            ).kiq(
                text=response_text,
                user_id=self.user_id,
                agent_id="DataAnalystAgent",
                role="assistant",
                run_id=self.project_id,
                extra_tags={"conversation_type": "data_analyst_output"}
            )
            logger.info(f"[Memory Plugin] ✓ Queued DataAnalyst output storage - Task ID: {task.task_id}")
        except Exception as e:
            logger.error(f"[Memory Plugin] ✗ Failed to queue DataAnalyst output: {str(e)}", exc_info=True)

    async def _store_data_analyst_to_subagent(self, message: str) -> None:
        """Store DataAnalyst's messages to sub-agents - NON-BLOCKING via Taskiq.

        Note: While sub-agents don't retrieve this history, storing parent→sub-agent
        messages is useful for debugging, tracking communication flow, and potential
        future analytics.
        """
        await self._queue_memory_storage_task(
            text=message,
            agent_name="DataAnalystAgent",
            role="assistant",
            extra_tags={"conversation_type": "data_analyst_to_subagent"}
        )
        logger.info("[Memory Plugin] ✓ Queued DataAnalyst to sub-agent message storage")

    # REMOVED: _store_subagent_response
    # Sub-agent memory storage is now disabled. Sub-agents are stateless and don't
    # benefit from conversation history. This optimization removes ~29% of total
    # memory records while maintaining full functionality.

    # ==================== Helper Methods ====================

    async def _capture_userbuddy_input_from_request(self, llm_request: LlmRequest) -> None:
        """Extract and persist current UserBuddy user input once per turn."""
        user_text = self._extract_user_request_from_llm_request(llm_request)
        if not user_text:
            logger.debug("[Memory Plugin] No explicit user request found in llm_request; skipping input storage")
            return
        if user_text == self._last_stored_user_input:
            logger.debug("[Memory Plugin] Skipping duplicate UserBuddy input in before_model_callback")
            return
        stored = await self._store_userbuddy_input(user_text)
        if stored:
            self._last_stored_user_input = user_text

    def _extract_user_request_from_llm_request(self, llm_request: LlmRequest) -> str:
        """Extract explicit current user request from an LLM request payload."""
        try:
            contents = getattr(llm_request, "contents", None) or []
            candidates = []
            for content in contents:
                text = self._extract_explicit_user_request(content)
                if text:
                    candidates.append(text)
            return candidates[-1] if candidates else ""
        except Exception as e:
            logger.error(f"[Memory Plugin] Error extracting user request from llm_request: {e}")
            return ""

    def _extract_explicit_user_request(self, content: Any) -> str:
        """Extract only explicit 'User Request:' payload from content/string."""
        try:
            if not content:
                return ""

            # Content object with parts
            if hasattr(content, "parts") and content.parts:
                request_parts = []
                for part in content.parts:
                    text = getattr(part, "text", None)
                    if not isinstance(text, str):
                        continue
                    text = text.strip()
                    if text.startswith("User Request:"):
                        req = text.split("User Request:", 1)[1].strip()
                        if req:
                            request_parts.append(req)
                return " ".join(request_parts) if request_parts else ""

            # String payload fallback
            if isinstance(content, str):
                marker = "User Request:"
                if marker in content:
                    return content.split(marker, 1)[1].strip()
                return ""

            return ""
        except Exception as e:
            logger.error(f"[Memory Plugin] Error extracting explicit user request: {e}")
            return ""

    def _has_function_call_part(self, llm_response: Any) -> bool:
        """Return True when any response part contains a function call."""
        try:
            contents = getattr(llm_response, "contents", None) or []
            for content in contents:
                parts = getattr(content, "parts", None) or []
                if any(getattr(part, "function_call", None) for part in parts):
                    return True

            content = getattr(llm_response, "content", None)
            if content:
                parts = getattr(content, "parts", None) or []
                if any(getattr(part, "function_call", None) for part in parts):
                    return True
        except Exception as e:
            logger.error(f"[Memory Plugin] Error checking function-call parts: {e}")
        return False

    # REMOVED: _extract_explanation_for_memory (no longer needed without sub-agent storage)

    async def _queue_memory_storage_task(
        self,
        text: str,
        agent_name: str,
        role: str = "assistant",
        extra_tags: dict = None
    ) -> None:
        """Queue memory storage using Taskiq for persistent, retriable background execution.

        Used for storing parent→sub-agent messages (ETL/DataAnalyst to sub-agents).
        Sub-agents don't retrieve this history, but it's stored for debugging and analytics.

        Args:
            text: Text to store in memory
            agent_name: Agent name for logging and tracking
            role: Message role (default: assistant)
            extra_tags: Additional tags for memory storage
        """
        try:
            # Queue Taskiq task (persistent, retriable, non-blocking)
            task = await store_agent_memory_task.kicker().with_labels(
                agent=agent_name,
                user_id=self.user_id,
                run_id=self.project_id
            ).kiq(
                text=text,
                writer_agent_id=agent_name,
                user_id=self.user_id,
                run_id=self.project_id,
                role=role,
                extra_tags=extra_tags or {}
            )

            logger.info(
                f"[Memory Plugin] ✓ Queued Taskiq storage for {agent_name} "
                f"({len(text)} chars) - Task ID: {task.task_id}"
            )

        except Exception as e:
            logger.error(
                f"[Memory Plugin] ✗ Failed to queue storage task for {agent_name}: {str(e)}",
                exc_info=True
            )

    def _extract_text_from_response(self, llm_response: Any) -> str:
        """Extract only text parts from LLM response, skipping function calls.

        Checks .contents (plural) then .content (singular), extracting only
        part.text values and ignoring function_call parts. Returns empty string
        if no text content found.
        """
        try:
            # Check .contents (plural) first — list of Content objects
            if hasattr(llm_response, "contents") and llm_response.contents:
                text_parts = []
                for content in llm_response.contents:
                    if hasattr(content, "parts") and content.parts:
                        for part in content.parts:
                            if getattr(part, "function_call", None):
                                continue
                            if hasattr(part, "text") and part.text:
                                text_parts.append(part.text)
                if text_parts:
                    return " ".join(text_parts)

            # Check .content (singular) — single Content object
            if hasattr(llm_response, "content") and llm_response.content:
                content = llm_response.content
                if hasattr(content, "parts") and content.parts:
                    text_parts = []
                    for part in content.parts:
                        if getattr(part, "function_call", None):
                            continue
                        if hasattr(part, "text") and part.text:
                            text_parts.append(part.text)
                    if text_parts:
                        return " ".join(text_parts)

            # Fallback to .text attribute
            if hasattr(llm_response, "text") and llm_response.text:
                return llm_response.text

            return ""

        except Exception as e:
            logger.error(f"[Memory Plugin] Error extracting response text: {e}")
            return ""

    def _extract_message_to_user_text(self, response_text: str) -> str:
        """Extract message_to_user from a JSON response string if present.

        UserBuddy replies are expected to be JSON. This extracts only the
        user-facing field (`message_to_user`) and ignores bulky structured
        fields such as analysis_result/visualization. If parsing fails,
        returns the original text.
        """
        if not isinstance(response_text, str):
            return ""

        raw = response_text.strip()
        if not raw:
            return ""

        candidates = [raw]
        cleaned = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
        if cleaned and cleaned != raw:
            candidates.insert(0, cleaned)

        # Try parsing explicit JSON object spans as a fallback.
        json_span = re.search(r"\{[\s\S]*\}", cleaned or raw)
        if json_span:
            span_text = json_span.group(0).strip()
            if span_text and span_text not in candidates:
                candidates.insert(0, span_text)

        for candidate in candidates:
            try:
                payload = json.loads(candidate)
            except Exception:
                continue
            if isinstance(payload, dict):
                msg = payload.get("message_to_user")
                if isinstance(msg, str) and msg.strip():
                    return msg.strip()

        return raw

    def _extract_text_from_content(self, content: Any) -> str:
        """Extract clean user text from a Content object (e.g., user_content).

        Iterates content.parts and joins text parts, filtering out system
        prefixes and taking the explicit 'User Request:' value when present.
        Returns empty string if no meaningful text found.
        """
        try:
            if not content:
                return ""

            # Content object with .parts
            if hasattr(content, "parts") and content.parts:
                explicit_request_parts = []
                text_parts = []
                for part in content.parts:
                    if hasattr(part, "text") and part.text:
                        text = part.text.strip()
                        # Keep only explicit user request when present.
                        if text.startswith("User Request:"):
                            req = text.split("User Request:", 1)[1].strip()
                            if req:
                                explicit_request_parts.append(req)
                            continue

                        # Skip system-injected context blocks.
                        if (
                            text.startswith("User ID:")
                            or text.startswith("Project ID:")
                            or text.startswith("Available Files:")
                            or text.startswith("Previous User-UserBuddy conversation context:")
                            or text.startswith("### User Preferences:")
                            or text.startswith("=== CONVERSATION SUMMARY ===")
                        ):
                            continue
                        if text:
                            text_parts.append(text)
                if explicit_request_parts:
                    return " ".join(explicit_request_parts)
                if text_parts:
                    return " ".join(text_parts)

            # Plain string fallback
            if isinstance(content, str):
                return content.strip()

            return ""

        except Exception as e:
            logger.error(f"[Memory Plugin] Error extracting content text: {e}")
            return ""

    def _format_raw_turns(self, turns: list) -> str:
        """Format raw conversation turn pairs into readable text for LLM context.

        Args:
            turns: List of dicts with 'user' and 'assistant' keys.

        Returns:
            Formatted string with numbered turns.
        """
        lines = []
        for i, turn in enumerate(turns, 1):
            lines.append(f"Turn {i}:")
            lines.append(f"  User: {turn.get('user', '')}")
            lines.append(f"  Assistant: {turn.get('assistant', '')}")
            lines.append("")
        return "\n".join(lines)

    def _format_conversation_context(self, conversations: list) -> str:
        """Format conversation history into readable context for LLM."""
        try:
            if not conversations:
                return ""

            formatted_context = []
            for i, conversation in enumerate(conversations, 1):
                formatted_context.append(f"{i}. {conversation}")

            return "\n".join(formatted_context)

        except Exception as e:
            logger.error(f"[Memory Plugin] Error formatting conversation context: {str(e)}")
            return ""

    # REMOVED: _get_agent_response_from_state (no longer needed without sub-agent storage)
    # REMOVED: _get_conversation_type (no longer needed without sub-agent storage)
