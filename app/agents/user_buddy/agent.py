"""
User Buddy Agent
This module contains Creo, the Zenstatement platform guide agent.
"""
import os
from typing import Optional, Dict
from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.tools import FunctionTool
from app.services.logging_service import get_logger
from app.utils.observability_util import hybrid_tracer_user_buddy
from app.services.intent_context import get_intent
from app.services.intent_config import get_user_buddy_config
from app.agents.user_buddy.tools.billing_knowledge_retrieval_tool import (
    billing_knowledge_retrieval,
)
logger = get_logger(__name__)


def get_user_buddy_agent(
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    api_version: Optional[str] = None,
    extra_headers: Optional[Dict[str, str]] = None
):
    """
    Create Creo, the platform guide agent.

    Args:
        base_url: Optional base URL override (for custom gateway; None uses default)
        api_key: Optional Anthropic API key
        api_version: Optional API version
        extra_headers: Optional extra headers
    Returns:
        LlmAgent: Creo agent instance
    """
    logger.info("Creating Creo platform guide agent")
    anthropic_api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
    anthropic_base_url = base_url  # None means litellm uses default routing
    if not anthropic_api_key:
        error_msg = (
            "Anthropic API key not configured. "
            "Please set ANTHROPIC_API_KEY environment variable."
        )
        logger.error(error_msg)
        raise ValueError(error_msg)
    timeout_seconds = int(os.getenv("REQUEST_TIMEOUT") or "900")
    
    # Get detected intent/complexity from ContextVar
    complexity = get_intent()
    logger.info(f"[User Buddy Agent] Detected complexity: {complexity}")
    
    # Look up model and instruction based on complexity
    config = get_user_buddy_config(complexity)
    model_name = config["model"]
    instruction = config["instruction"]
    max_output_tokens = int(os.getenv("USER_BUDDY_MAX_OUTPUT_TOKENS") or "16384")
    
    logger.info(f"[User Buddy Agent] Selected configuration for complexity '{complexity}':")
    logger.info(f"  Model: {model_name}")
    logger.info(f"  Timeout: {timeout_seconds}s")
    logger.info(f"  Max output tokens: {max_output_tokens}")
    
    # Create a mapping from function names to FunctionTool instances
    tool_map = {
        "billing_knowledge_retrieval": FunctionTool(func=billing_knowledge_retrieval),
    }
    
    # Check if tool_names is specified in config
    tool_names = config.get("tool_names")
    if tool_names and isinstance(tool_names, list) and len(tool_names) > 0:
        # Filter tools based on tool_names
        selected_tools = []
        for tool_name in tool_names:
            if tool_name in tool_map:
                selected_tools.append(tool_map[tool_name])
            else:
                logger.warning(
                    f"[User Buddy Agent] Tool '{tool_name}' specified in config but not found. "
                    f"Available tools: {list(tool_map.keys())}"
                )
        logger.info(
            f"[User Buddy Agent] Tool filtering enabled. Including {len(selected_tools)} tools: "
            f"{tool_names}"
        )
    else:
        # Include all tools (default behavior)
        selected_tools = list(tool_map.values())
        logger.info(
            f"[User Buddy Agent] No tool filtering specified. Including all {len(selected_tools)} tools"
        )
    
    # Create User Buddy agent with dynamically selected model and instruction
    # Pass credentials directly via base_url parameter - this keeps them isolated
    # and doesn't affect other agents using different Azure deployments
    user_buddy_agent = LlmAgent(
        name="UserBuddy",
        model=LiteLlm(
            model_name,
            api_key=anthropic_api_key,
            api_version=api_version,
            timeout=timeout_seconds,
            extra_headers=extra_headers,
            max_tokens=max_output_tokens,
        ),
        instruction=instruction,
        include_contents='none',
        description="Creo, a Zenstatement platform guide that answers product questions using platform knowledge bases",
        tools=selected_tools,
        before_agent_callback=hybrid_tracer_user_buddy.before_agent_callback,
        after_agent_callback=hybrid_tracer_user_buddy.after_agent_callback,
        before_model_callback=hybrid_tracer_user_buddy.before_model_callback,
        after_model_callback=hybrid_tracer_user_buddy.after_model_callback,
        before_tool_callback=hybrid_tracer_user_buddy.before_tool_callback,
        after_tool_callback=hybrid_tracer_user_buddy.after_tool_callback,
    )
    logger.info("Creo agent created successfully with Anthropic API credentials")
    return user_buddy_agent
