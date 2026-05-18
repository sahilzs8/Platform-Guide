"""
Anthropic-Aware Opik Tracer Adapter

This module provides a custom OpikTracer that properly handles token usage
metadata from Anthropic/Claude API responses when used with Google ADK.

Issue: 
- Google ADK returns usage_metadata in Google format (candidates_token_count, prompt_token_count)
- But custom_metadata has Anthropic format mixed with OpenAI format
- Opik detects provider as GOOGLE_AI and expects Google format
- Validation fails because the formats don't match

Solution: Override before_model_callback to set provider as ANTHROPIC instead of GOOGLE_AI,
so Opik validates against the correct schema.
"""

from opik.integrations.adk import OpikTracer
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from typing import Any
import logging

logger = logging.getLogger(__name__)


class AnthropicAwareOpikTracer(OpikTracer):
    """
    Extended OpikTracer that properly handles Anthropic models via Google ADK.
    
    The key insight: Google ADK normalizes all responses to Google format, but
    Opik needs to know the original provider was Anthropic to properly parse
    the usage metadata that ADK puts in custom_metadata.
    """
    
    def before_model_callback(
        self, 
        callback_context: CallbackContext,
        llm_request: LlmRequest,
        *args: Any,
        **kwargs: Any
    ) -> None:
        """
        Override to correctly identify Anthropic as the provider.
        
        The issue: When using Claude via Azure Anthropic with Google ADK,
        the provider is detected as GOOGLE_AI instead of ANTHROPIC, causing
        Opik to validate usage metadata against the wrong schema.
        
        Args:
            callback_context: ADK callback context
            llm_request: LLM request object
        """
        super().before_model_callback(
            callback_context=callback_context,
            llm_request=llm_request,
            *args,
            **kwargs
        )
        
        try:
            # Check if the model is Claude/Anthropic
            model_name = llm_request.model.lower() if hasattr(llm_request, 'model') else ""
            
            is_anthropic = (
                'claude' in model_name or 
                'anthropic' in model_name or
                'haiku' in model_name or
                'sonnet' in model_name or
                'opus' in model_name
            )
            
            if is_anthropic:
                # Get the current span that was just created by parent
                from opik import context_storage
                current_span = context_storage.top_span_data()
                
                if current_span is not None:
                    # Override the provider to ANTHROPIC so Opik uses correct schema
                    current_span.provider = "anthropic"
                    
                    logger.debug(
                        f"[OpikAdapter] ✓ Set provider to 'anthropic' for model: {model_name}"
                    )
                else:
                    logger.warning(
                        "[OpikAdapter] No current span found to update provider"
                    )
                    
        except Exception as e:
            logger.error(
                f"[OpikAdapter] Error setting Anthropic provider: {e}",
                exc_info=True
            )
