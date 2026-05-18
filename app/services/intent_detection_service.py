"""
Intent Detection Service

This service detects query complexity using Gemini Flash model to determine which model should be used.
Uses Gemini Flash (via LiteLLM) for text classification into three complexity levels.
"""

from typing import Dict, Literal, Any, Optional
from pydantic import BaseModel, Field, field_validator
from app.services.logging_service import get_logger
from app.services.intent_prompts import USER_BUDDY_INTENT_PROMPT
from app.services.memory_service import MemoryService
import os
import json
import asyncio

logger = get_logger(__name__)

ComplexityLevel = Literal["simple", "complex", "very_complex"]


class IntentDetectionResult(BaseModel):
    complexity: ComplexityLevel = Field(...)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(...)

    @field_validator("confidence", mode="before")
    @classmethod
    def _coerce_confidence(cls, v: Any) -> float:
        return float(v)


class IntentDetectionService:
    """
    Service for detecting query complexity using Gemini Flash model.
    
    Uses Gemini Flash for text classification to determine if a query is:
    - simple: Straightforward queries, single-step operations
    - complex: Multi-step reasoning, moderate ambiguity
    - very_complex: Highly ambiguous, advanced reasoning needs
    """
    
    def __init__(self, model_name: Optional[str] = None, api_key: Optional[str] = None):
        """
        Initialize the intent detection service with Gemini Flash.
        
        Args:
            model_name: Gemini model name. Default: "gemini-3-flash-preview"
            api_key: Gemini API key. Default: from GEMINI_API_KEY or GOOGLE_API_KEY env var
        """
        # Get model name, default to gemini-3-flash-preview
        base_model_name = model_name or os.getenv("INTENT_DETECTION_MODEL", "gemini-3-flash-preview")
        
        # Ensure model name has 'gemini/' prefix for LiteLLM to use direct Gemini API (not Vertex AI)
        if not base_model_name.startswith("gemini/"):
            self.model_name = f"gemini/{base_model_name}"
        else:
            self.model_name = base_model_name
        
        # Try GEMINI_API_KEY first, then GOOGLE_API_KEY (LiteLLM uses GOOGLE_API_KEY)
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        
        if not self.api_key:
            logger.warning("[Intent Detection Service] GEMINI_API_KEY or GOOGLE_API_KEY not found in environment")
        
        logger.info(f"[Intent Detection Service] Initialized with model: {self.model_name}")
    
    async def detect_complexity(
        self, 
        user_message: str, 
        agent_name: Optional[str] = None,
        user_id: Optional[str] = None,
        run_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Detect the complexity level of a user message using Gemini Flash.
        
        Args:
            user_message: The user's message/query
            agent_name: Optional agent name (currently unused, kept for backward compatibility)
            user_id: Optional user ID to retrieve conversation history from memory
            run_id: Optional run/project ID to retrieve conversation history from memory
            
        Returns:
            Dict with keys:
                - complexity: "simple" | "complex" | "very_complex"
                - confidence: float (0.0 to 1.0)
                - reason: str (brief explanation)
        """
        logger.info(f"[Intent Detection Service] Detecting complexity for message (agent: {agent_name or 'default'})")
        
        if not self.api_key:
            logger.warning("[Intent Detection Service] GEMINI_API_KEY/GOOGLE_API_KEY not available, using placeholder")
            return {
                "complexity": "simple",
                "confidence": 1.0,
                "reason": "GEMINI_API_KEY/GOOGLE_API_KEY not configured - using default simple"
            }
        
        try:
            import litellm
            
            # Retrieve raw user messages from memory if user_id and run_id are provided
            # Get raw messages instead of condensed summaries to get actual conversation history
            conversation_context = ""
            if user_id and run_id:
                try:
                    memory_service = MemoryService()
                    # Get raw user messages from UserBuddy conversations (last 10 messages)
                    # Use get_recent_by to get raw messages filtered by agent_id
                    raw_messages = memory_service.get_recent_by(
                        user_id=user_id,
                        run_id=run_id,
                        tags={"agent_id": "UserBuddy"},
                        k=10  # Fetch up to 10 raw messages
                    )
                    
                    if raw_messages:
                        # Format conversation history
                        formatted_context = []
                        for i, message in enumerate(raw_messages, 1):
                            formatted_context.append(f"{i}. {message}")
                        
                        conversation_context = "\n".join(formatted_context)
                        logger.info(f"[Intent Detection Service] Retrieved {len(raw_messages)} raw UserBuddy conversation messages from memory")
                    else:
                        logger.debug(f"[Intent Detection Service] No raw messages found for user_id={user_id}, run_id={run_id}")
                except Exception as e:
                    logger.warning(f"[Intent Detection Service] Failed to retrieve conversation history: {str(e)}")
                    # Continue without conversation context if retrieval fails
            
            # Build the prompt with conversation context if available
            if conversation_context:
                context_section = f"\n\nPrevious conversation context (last 10 user messages):\n{conversation_context}\n"
            else:
                context_section = ""
            
            # Use UserBuddy prompt (SQL intent detection removed)
            base_prompt = USER_BUDDY_INTENT_PROMPT.format(user_message=user_message)
            
            # Append conversation context to the prompt
            prompt = base_prompt + context_section

            # Call Gemini Flash via LiteLLM with structured output schema
            # Pass api_key explicitly to avoid race conditions from mutating global os.environ
            # This makes the call async-safe and thread-safe
            # Use output schema (similar to Google ADK agents) to enforce structured JSON response
            # Add timeout to prevent indefinite hangs if API is slow/unresponsive
            response = await asyncio.wait_for(
                litellm.acompletion(
                    model=self.model_name,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                    api_key=self.api_key,  
                    temperature=0.3,  
                    response_format={
                        "type": "json_schema",
                        "json_schema": IntentDetectionResult.model_json_schema()
                    },
                ),
                timeout=10.0  # 10 second timeout for classification calls
            )
            
            # Extract and parse structured response using output schema
            # With response_format schema, the response should be valid JSON matching IntentDetectionResult
            response_text = response.choices[0].message.content.strip()
            
            # Log the raw agent output for debugging
            logger.info(f"[Intent Detection Service] Agent output: {response_text}")
            
            try:
                # Remove markdown code blocks if present (some models may still wrap JSON)
                if response_text.startswith("```"):
                    response_text = response_text.split("```")[1]
                    if response_text.startswith("json"):
                        response_text = response_text[4:]
                    response_text = response_text.strip()
                
                # Parse JSON and validate against Pydantic schema (similar to Google ADK output_schema)
                parsed = IntentDetectionResult.model_validate_json(response_text)

                reason = parsed.reason or f"Gemini Flash classification: {parsed.complexity}"
                logger.info(
                    f"[Intent Detection Service] Detected complexity: {parsed.complexity} (confidence: {parsed.confidence:.2f})"
                )

                return {
                    "complexity": parsed.complexity,
                    "confidence": parsed.confidence,
                    "reason": reason,
                }
                
            except json.JSONDecodeError as e:
                logger.error(f"[Intent Detection Service] Failed to parse JSON response: {response_text[:100]}... Error: {str(e)}")
                # Fallback: try to extract complexity from text
                response_lower = response_text.lower()
                if "very_complex" in response_lower or "very complex" in response_lower:
                    complexity = "very_complex"
                elif "complex" in response_lower:
                    complexity = "complex"
                else:
                    complexity = "simple"
                
                return {
                    "complexity": complexity,
                    "confidence": 0.7,
                    "reason": f"Parsed from text response (JSON parse failed): {response_text[:100]}"
                }
                
        except asyncio.TimeoutError:
            logger.error("[Intent Detection Service] API call timed out after 10s")
            # Fallback to simple on timeout
            return {
                "complexity": "simple",
                "confidence": 0.5,
                "reason": "API timeout after 10s - defaulting to simple"
            }
        except Exception as e:
            logger.error(f"[Intent Detection Service] Error during classification: {str(e)}", exc_info=True)
            # Fallback to simple on error
            return {
                "complexity": "simple",
                "confidence": 0.5,
                "reason": f"Classification error - defaulting to simple: {str(e)}"
            }

