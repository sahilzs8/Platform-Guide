"""
OpenAI/GPT-Aware Opik Tracer Adapter

Sets provider to "openai" for GPT / Azure OpenAI models when used with Google ADK,
so Opik can automatically calculate total_estimated_cost from token usage.
"""

import logging
from typing import Any

from opik import context_storage
from opik.integrations.adk import OpikTracer

logger = logging.getLogger(__name__)


class OpenAIAwareOpikTracer(OpikTracer):
    """
    Tracer for GPT/Azure OpenAI: sets provider to "openai" so Opik can
    compute cost from usage (tokens).
    """

    def before_model_callback(
        self,
        callback_context: Any,
        llm_request: Any,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().before_model_callback(
            callback_context=callback_context,
            llm_request=llm_request,
            *args,
            **kwargs,
        )
        try:
            model_name = (getattr(llm_request, "model", None) or "").lower()
            current_span = context_storage.top_span_data()
            if current_span is None:
                return
            provider = (getattr(current_span, "provider", None) or "").lower()
            if "gpt" in model_name or provider == "azure_ai":
                current_span.provider = "openai"
                logger.debug("[OpikAdapter] Set provider to 'openai' for GPT model: %s", model_name)
        except Exception as e:
            logger.debug("[OpikAdapter] OpenAIAwareOpikTracer before_model: %s", e)
