"""
Hindsight Plugin for User Buddy Agent

This plugin provides PRIMARY storage for conversations using Hindsight's memory system.
It works behind the scenes, hooking into the agent's lifecycle to:
- Store user messages before model execution (using retain) - PRIMARY STORAGE
- Store agent responses after model execution (using retain) - PRIMARY STORAGE
- Retrieve relevant memories before model execution (using recall)
- Generate opinions periodically using reflect() to learn patterns and form beliefs

This uses Hindsight's advanced memory system with semantic search, entity tracking,
temporal reasoning, and opinion formation. All conversations are stored in Hindsight
PostgreSQL database for search and retrieval.
"""

import asyncio
from typing import Any
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.plugins.base_plugin import BasePlugin
from app.services.logging_service import get_logger
from app.services.hindsight_service import HindsightService
from google.genai import types as genai_types

logger = get_logger(__name__)


class HindsightPlugin(BasePlugin):
    """
    Hindsight Plugin for storing conversations using Hindsight's memory system.
    
    This plugin provides PRIMARY storage for conversations in Hindsight PostgreSQL:
    - Stores user messages before model execution using Hindsight's retain() - fire-and-forget
    - Stores agent responses after model execution using Hindsight's retain() - fire-and-forget
    - Generates opinions periodically using Hindsight's reflect() to learn patterns
    
    Note: This plugin does NOT retrieve or inject memories into LLM context.
    Memory search is available via memory_search_tool when explicitly called.
    
    Uses f"{user_id}_{project_id}" as bank_id for memory isolation per user-project combination.
    """
    
    # Class-level dictionary to track interaction counts per bank_id
    # This persists across plugin instances (since a new plugin is created for each request)
    _interaction_counts: dict[str, int] = {}

    # Mental model name we create/refresh so reflect() uses it (see https://hindsight.vectorize.io/developer/api/mental-models)
    MENTAL_MODEL_USER_CONTEXT_NAME = "User Preferences & project context"
    
    def __init__(self, user_id: str, project_id: str, reflect_interval: int = 5) -> None:
        """
        Initialize the Hindsight plugin with user and project context.
        
        Args:
            user_id: Required user identity.
            project_id: Required project/run identity.
            reflect_interval: Number of interactions before generating opinions via reflect().
                             Set to 0 to disable opinion generation. Default: 5.
        """
        super().__init__(name="hindsight_plugin")
        self.user_id = user_id
        self.project_id = project_id
        # Bank ID format: f"{user_id}_{project_id}" to match memory_search_tool
        self.bank_id = f"{user_id}_{project_id}"
        self.hindsight_service = HindsightService()
        self.reflect_interval = reflect_interval
        # Use class-level dictionary to persist interaction count across plugin instances
        if self.bank_id not in HindsightPlugin._interaction_counts:
            HindsightPlugin._interaction_counts[self.bank_id] = 0
        logger.info(f"[Hindsight Plugin] Initialized for user: {self.user_id}, project: {self.project_id}, bank_id: {self.bank_id}, reflect_interval: {reflect_interval}, current interaction_count: {HindsightPlugin._interaction_counts[self.bank_id]}")
    
    async def before_model_callback(
        self, *, callback_context: CallbackContext, llm_request: LlmRequest
    ) -> None:
        """
        Store user message in Hindsight before model execution.

        For UserBuddy agent, extracts the user query and:
        1. Stores the user message in Hindsight (primary storage) - fire-and-forget
        
        Note: Memory retrieval/injection is NOT performed here. Hindsight is only used
        for storage. Search is available via memory_search_tool when explicitly called.
        """
        logger.info(f"[Hindsight Plugin] Before model callback started for user: {self.user_id}")
        
        try:
            agent_name = callback_context.agent_name
            logger.info(f"[Hindsight Plugin] Processing before model callback for agent: {agent_name}")
            
            # Only process UserBuddy agent
            if agent_name != "UserBuddy":
                logger.debug(f"[Hindsight Plugin] Skipping {agent_name} - only processing UserBuddy")
                return
            
            # Get Hindsight client
            client = self.hindsight_service.get_client()
            if not client:
                logger.warning("[Hindsight Plugin] Hindsight client not available, skipping memory operations")
                return
            
            # Extract user query using structured ADK access
            user_query = self._extract_user_query_from_context(callback_context)
            if not user_query:
                logger.debug("[Hindsight Plugin] No user query found in context, skipping memory operations")
                return
            
            # Store user message in Hindsight (primary storage) - fire-and-forget (non-blocking)
            # Use asyncio.create_task to run in background without blocking
            try:
                user_message = user_query
                
                logger.info(f"[Hindsight Plugin] Storing user message in Hindsight (length: {len(user_message)} chars) - fire-and-forget (non-blocking)")
                
                # Create background task - truly non-blocking
                async def _store_user_message():
                    try:
                        retain_response = await client.aretain_batch(
                            bank_id=self.bank_id,
                            items=[{
                                "content": user_message,
                                "context": "User message to UserBuddy agent"
                            }],
                            retain_async=True  # Fire-and-forget: returns immediately after queuing
                        )
                        if retain_response and retain_response.success:
                            logger.info("[Hindsight Plugin] ✓ User message queued for storage in Hindsight (async)")
                        else:
                            logger.warning("[Hindsight Plugin] User message storage returned success=False")

                        retain_preference = await client.aretain(
                            bank_id="user_preferences",
                            content=user_message,
                            tags=[f"user:{self.user_id}"]
                        )
                        if not (retain_preference and retain_preference.success):
                            logger.warning("[Hindsight Plugin] User message storage returned success=False")
                    except Exception as e:
                        logger.error(f"[Hindsight Plugin] Error storing user message in background: {str(e)}", exc_info=True)
                
                # Fire-and-forget: don't await, let it run in background
                asyncio.create_task(_store_user_message())
                logger.info("[Hindsight Plugin] User message storage task created (running in background)")

                # Get user preferences
                recall_results = await client.arecall(
                        bank_id="user_preferences",
                        query="Get general user preferences",
                        max_tokens=2048,
                        budget="mid",
                        tags=[f"user:{self.user_id}"]
                    )
                
                formatted_results = []
                for idx, result in enumerate(recall_results, 1):
                    # Extract text from RecallResult
                    text = ""
                    if hasattr(result, 'text'):
                        text = result.text
                    elif hasattr(result, 'content'):
                        text = result.content
                    else:
                        text = str(result)

                    if text:
                        # Extract fact type if available
                        fact_type = None
                        if hasattr(result, 'fact_type'):
                            fact_type = result.fact_type
                        elif hasattr(result, 'type'):
                            fact_type = result.type

                        formatted_results.append({
                            "rank": idx,
                            "text": text,
                            "source": "hindsight",  # All results from Hindsight
                            "collection": fact_type or "hindsight"  # Use fact_type if available
                        })



                user_preferences = "### User Preferences:\n" + "\n".join([res["text"] for res in formatted_results])
                user_pref = genai_types.Content(
                                role="user",
                                parts=[genai_types.Part.from_text(text=user_preferences)],
                            )
                llm_request.contents.append(user_pref)

                    
            except Exception as e:
                logger.error(f"[Hindsight Plugin] Error creating user message storage task: {str(e)}", exc_info=True)
                # Don't break agent execution on storage failure
            
            logger.info(f"[Hindsight Plugin] Before model callback completed for agent: {agent_name}")
            
        except Exception as e:
            logger.error(f"[Hindsight Plugin] Error in before_model_callback: {str(e)}", exc_info=True)
            # Don't break agent execution on plugin failure
    
    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: Any
    ) -> None:
        """
        Store agent response in Hindsight after model execution (primary storage).
        
        For UserBuddy agent, extracts the response and uses Hindsight's retain()
        to store it in the memory bank. This completes the conversation storage
        (user message was stored in before_model_callback).
        """
        logger.info(f"[Hindsight Plugin] After model callback started for user: {self.user_id}")
        
        try:
            agent_name = callback_context.agent_name
            logger.info(f"[Hindsight Plugin] Processing after model callback for agent: {agent_name}")
            
            # Only process UserBuddy agent
            if agent_name != "UserBuddy":
                logger.debug(f"[Hindsight Plugin] Skipping {agent_name} - only processing UserBuddy")
                return
            
            # Get Hindsight client
            client = self.hindsight_service.get_client()
            if not client:
                logger.warning("[Hindsight Plugin] Hindsight client not available, skipping memory storage")
                return
            
            # Extract response text from llm_response
            response_text = self._extract_response_text(llm_response)
            if not response_text:
                logger.debug("[Hindsight Plugin] No response text found, skipping memory storage")
                return
            
            # Limit response size to avoid issues
            response_text = response_text[:5000] if len(response_text) > 5000 else response_text
            
            # Extract user query for better context
            user_query = self._extract_user_query_from_context(callback_context)
            context = f"UserBuddy response to: {user_query}" if user_query else "UserBuddy agent response"
            
            logger.info(f"[Hindsight Plugin] Storing response in Hindsight (length: {len(response_text)} chars) - fire-and-forget (non-blocking)")
            
            # Increment interaction count synchronously BEFORE checking for reflect
            # This ensures the count is accurate when we check if reflect should fire
            HindsightPlugin._interaction_counts[self.bank_id] = HindsightPlugin._interaction_counts.get(self.bank_id, 0) + 1
            current_count = HindsightPlugin._interaction_counts[self.bank_id]
            logger.info(f"[Hindsight Plugin] Interaction count for bank {self.bank_id}: {current_count}")
            
            # Store response using Hindsight's async retain - fire-and-forget (non-blocking)
            # Use asyncio.create_task to run in background without blocking
            try:
                # Create background task - truly non-blocking
                async def _store_agent_response():
                    try:
                        retain_response = await client.aretain_batch(
                            bank_id=self.bank_id,
                            items=[{
                                "content": response_text,
                                "context": context
                            }],
                            retain_async=True  # Fire-and-forget: returns immediately after queuing
                        )
                        if retain_response and retain_response.success:
                            logger.info("[Hindsight Plugin] ✓ Agent response queued for storage in Hindsight (async)")
                        else:
                            logger.warning("[Hindsight Plugin] Memory storage returned success=False")
                    except Exception as e:
                        logger.error(f"[Hindsight Plugin] Error storing agent response in background: {str(e)}", exc_info=True)
                
                # Fire-and-forget: don't await, let it run in background
                asyncio.create_task(_store_agent_response())
                logger.info("[Hindsight Plugin] Agent response storage task created (running in background)")
                    
            except Exception as e:
                logger.error(f"[Hindsight Plugin] Error creating agent response storage task: {str(e)}", exc_info=True)
                # Don't break agent execution on memory storage failure
            
            # Periodically generate opinions using reflect() - fire-and-forget (non-blocking)
            # This helps the agent learn patterns and form beliefs over time
            if self.reflect_interval > 0 and current_count > 0 and current_count % self.reflect_interval == 0:
                # Create background task for opinion generation - truly non-blocking
                asyncio.create_task(self._generate_opinions(client, user_query))
                logger.info(f"[Hindsight Plugin] Opinion generation task created (running in background, interaction #{current_count})")
            
            logger.info(f"[Hindsight Plugin] After model callback completed for agent: {agent_name}")
            
        except Exception as e:
            logger.error(f"[Hindsight Plugin] Error in after_model_callback: {str(e)}", exc_info=True)
            # Don't break agent execution on plugin failure
    
    # ==================== Helper Methods ====================
    
    def _extract_user_query_from_context(self, callback_context: CallbackContext) -> str:
        """
        Extract user query from callback context.
        
        Uses callback_context.user_content to get the original user message.
        
        Args:
            callback_context: Callback context with request information
            
        Returns:
            User query string, or empty string if not found
        """
        try:
            # Extract from user_content (the correct ADK property)
            if hasattr(callback_context, 'user_content') and callback_context.user_content:
                content = callback_context.user_content
                
                # Extract text from Content object
                if hasattr(content, 'parts') and content.parts:
                    text_parts = []
                    for part in content.parts:
                        if hasattr(part, 'text') and part.text:
                            text_parts.append(str(part.text))
                    
                    if text_parts:
                        full_text = "\n".join(text_parts)
                        # Extract from "User Request:" if present
                        if "User Request:" in full_text:
                            parts = full_text.split("User Request:", 1)
                            if len(parts) > 1:
                                return parts[1].strip()
                        return full_text
                
                # Fallback: convert entire content to string
                return str(content)
            
            return ""
            
        except Exception as e:
            logger.debug(f"[Hindsight Plugin] Error extracting user query from context: {str(e)}")
            return ""
    
    def _extract_response_text(self, llm_response: Any) -> str:
        """
        Extract response text from LLM response.
        
        Args:
            llm_response: LLM response object
            
        Returns:
            Response text string, or empty string if not found
        """
        try:
            if hasattr(llm_response, 'contents'):
                # Extract text from contents
                text_parts = []
                for content in llm_response.contents:
                    if hasattr(content, 'parts') and content.parts:
                        for part in content.parts:
                            if hasattr(part, 'text') and part.text:
                                text_parts.append(part.text)
                if text_parts:
                    return " ".join(text_parts)
            
            if hasattr(llm_response, 'text'):
                return llm_response.text
            
            # Fallback: convert to string
            return str(llm_response)
            
        except Exception as e:
            logger.error(f"[Hindsight Plugin] Error extracting response text: {str(e)}")
            return ""
    
    async def _generate_opinions(self, client: Any, user_query: str) -> None:
        """
        Generate opinions using Hindsight's reflect() function.
        
        Opinions are automatically stored by Hindsight when reflect() is called.
        This helps the agent learn patterns and form beliefs based on accumulated experiences.
        
        Args:
            client: Hindsight client instance
            user_query: The user's query for context
        """
        try:
            current_count = HindsightPlugin._interaction_counts.get(self.bank_id, 0)
            logger.info(f"[Hindsight Plugin] Generating opinions via reflect() (interaction #{current_count})")
            
            # Use a general query to help the agent learn patterns
            reflect_query = (
                "What patterns and preferences have emerged from my interactions with this user? "
                "What should I remember about their communication style, needs, and preferences?"
            )
            
            reflect_response = await client.areflect(
                bank_id=self.bank_id,
                query=reflect_query,
                budget="mid",  # Use mid budget for better opinion generation
                context=f"Recent interaction: User asked: {user_query}"
            )
            
            if reflect_response and reflect_response.text:
                logger.info("[Hindsight Plugin] ✓ Generated opinions via reflect()")
                logger.debug("[Hindsight Plugin] Reflect response: %s...", reflect_response.text[:200])

                # Create or refresh mental model so future reflect() calls use this curated summary first
                await self._ensure_mental_model()
            else:
                logger.warning("[Hindsight Plugin] Reflect returned no response")
                
        except Exception as e:
            logger.error(f"[Hindsight Plugin] Error generating opinions via reflect(): {str(e)}", exc_info=True)
            # Don't break agent execution on opinion generation failure

    async def _ensure_mental_model(self) -> None:
        """
        Create or refresh the 'User & project context' mental model for this bank.
        Mental models are saved reflect responses; reflect() checks them first for consistency and speed.
        See https://hindsight.vectorize.io/developer/api/mental-models
        """
        try:
            svc = self.hindsight_service
            list_resp = await svc.list_mental_models_async(self.bank_id)
            items = getattr(list_resp, "items", []) or []
            existing = next(
                (m for m in items if getattr(m, "name", None) == self.MENTAL_MODEL_USER_CONTEXT_NAME),
                None,
            )
            if existing:
                mid = getattr(existing, "id", None)
                if mid:
                    await svc.refresh_mental_model_async(self.bank_id, mid)
                    logger.info("[Hindsight Plugin] ✓ Refreshed mental model '%s'", self.MENTAL_MODEL_USER_CONTEXT_NAME)
                    return
            create_resp = await svc.create_mental_model_async(
                bank_id=self.bank_id,
                name=self.MENTAL_MODEL_USER_CONTEXT_NAME,
                source_query=(
                    "What patterns and preferences have emerged from my interactions with this user? "
                    "What should I remember about their communication style, needs, and preferences?"
                ),
                tags=[f"user:{self.user_id}", f"project:{self.project_id}"],
                trigger={"refresh_after_consolidation": True},
            )
            if create_resp and getattr(create_resp, "operation_id", None):
                logger.info(
                    "[Hindsight Plugin] ✓ Created mental model '%s' (operation_id=%s)",
                    self.MENTAL_MODEL_USER_CONTEXT_NAME,
                    getattr(create_resp, "operation_id", ""),
                )
            else:
                logger.debug("[Hindsight Plugin] Mental model create returned no operation_id")
        except Exception as e:
            logger.warning("[Hindsight Plugin] Mental model create/refresh skipped: %s", e)
    