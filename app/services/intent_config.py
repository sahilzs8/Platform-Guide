"""
Intent Configuration

This module contains dictionaries mapping detected intent/complexity levels to
agent configuration (model and instruction). These configurations are used by
get_*_agent() functions to dynamically create agents based on detected intent.
"""

from typing import Dict, Any
from app.agents.user_buddy.core_instruction import CREO_GUIDE_INSTRUCTION
from app.services.logging_service import get_logger

logger = get_logger(__name__)

# UserBuddy agent intent configuration
# Maps complexity levels to model and instruction configurations
# Optional "tool_names" field can be used to filter which tools are available.
# If "tool_names" is present (list of function names), only those tools will be included.
# If "tool_names" is absent or empty, all tools will be included.
USER_BUDDY_INTENT_CONFIG: Dict[str, Dict[str, Any]] = {
    "simple": {
        "model": "claude-haiku-4-5",
        "instruction": CREO_GUIDE_INSTRUCTION,
        "tool_names": [
            "header_agent_tool",
            "schema_agent_tool",
            "derived_column_agent_tool",
            "recon_agent_tool",
            "read_file_configuration",
            "read_file_content",
            "get_file_summary",
            "recon_result_tool",
            "get_beta_recon_code_tool",
            "sql_agent_tool",
            #"visualization_agent_tool",
            "retrieve_business_knowledge",
            "memory_search_tool",
        ],
    },
    "complex": {
        "model": "claude-sonnet-4-6",
        "instruction": CREO_GUIDE_INSTRUCTION,
        "tool_names": [
            "header_agent_tool",
            "schema_agent_tool",
            "derived_column_agent_tool",
            "recon_agent_tool",
            "read_file_configuration",
            "read_file_content",
            "get_file_summary",
            "recon_result_tool",
            "get_beta_recon_code_tool",
            "sql_agent_tool",
            #"visualization_agent_tool",
            "retrieve_business_knowledge",
            "memory_search_tool",
        ],
    },
    "very_complex": {
        "model": "claude-sonnet-4-6",
        "instruction": CREO_GUIDE_INSTRUCTION,
        "tool_names": [
            "header_agent_tool",
            "schema_agent_tool",
            "derived_column_agent_tool",
            "recon_agent_tool",
            "read_file_configuration",
            "read_file_content",
            "get_file_summary",
            "recon_result_tool",
            "get_beta_recon_code_tool",
            "sql_agent_tool",
            #"visualization_agent_tool",
            "retrieve_business_knowledge",
            "memory_search_tool",
        ],
    },
}


def get_user_buddy_config(complexity: str) -> Dict[str, Any]:
    """
    Get the configuration for UserBuddy agent based on complexity level.
    
    Args:
        complexity: The complexity level ("simple", "complex", or "very_complex")
        
    Returns:
        Dictionary containing "model", "instruction", and optionally "tool_names" keys.
        - "model": Model name to use
        - "instruction": Instruction/prompt to use
        - "tool_names" (optional): List of function names to filter available tools.
          If present, only tools matching these names will be included.
          If absent or empty, all tools will be included.
        
    Raises:
        KeyError: If complexity level is not found (should not happen with valid input)
    """
    if complexity not in USER_BUDDY_INTENT_CONFIG:
        logger.warning(
            f"[Intent Config] Unknown complexity level '{complexity}', defaulting to 'simple'"
        )
        complexity = "simple"
    
    config = USER_BUDDY_INTENT_CONFIG[complexity]
    logger.info(
        f"[Intent Config] Selected UserBuddy config for complexity '{complexity}': "
        f"model={config['model']}"
    )
    return config
