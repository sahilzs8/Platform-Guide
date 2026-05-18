"""
Simple LLM Logger Service

A specialized logger for tracking LLM input and output with color-coded formatting.
This logger integrates with the existing logging service and provides simple
methods for logging LLM requests and responses with different colors.

Features:
- Color-coded LLM input (blue) and output (green) logging
- Memory retrieval logging (purple) and memory storage logging (orange)
- Configurable enable/disable functionality
- Integration with existing logging service
"""

import logging
from typing import Optional
from colorama import Fore, Style, init as colorama_init

# Initialize colorama for cross-platform color support
colorama_init(autoreset=True)

from app.services.logging_service import get_logger


class LLMLogger:
    """
    Simple logger for LLM input and output tracking.
    
    This logger provides color-coded logging for LLM interactions:
    - Input messages: Blue color
    - Output responses: Green color
    - Memory retrieval: Purple color
    - Memory storage: Orange color
    """
    
    # Color definitions
    INPUT_COLOR = Fore.BLUE + Style.BRIGHT
    OUTPUT_COLOR = Fore.GREEN + Style.BRIGHT
    MEMORY_RETRIEVAL_COLOR = Fore.MAGENTA + Style.BRIGHT  # Purple for memory retrieval
    MEMORY_STORAGE_COLOR = Fore.LIGHTRED_EX + Style.BRIGHT  # Orange for memory storage
    RESET_COLOR = Style.RESET_ALL
    
    def __init__(self, name: str = "LLMLogger", enabled: bool = True):
        """
        Initialize the LLM Logger.
        
        Args:
            name: Logger name
            enabled: Whether LLM logging is enabled
        """
        self.logger = get_logger(name)
        self.enabled = enabled
    
    def log_input(self, message: str, agent_name: Optional[str] = None) -> None:
        """
        Log LLM input with blue color.
        
        Args:
            message: The input message/prompt
            agent_name: Name of the agent making the request
        """
        if not self.enabled:
            return
            
        if agent_name:
            formatted_message = f"{self.INPUT_COLOR}[{agent_name}] INPUT: {message}{self.RESET_COLOR}"
        else:
            formatted_message = f"{self.INPUT_COLOR}INPUT: {message}{self.RESET_COLOR}"
        
        self.logger.info(formatted_message)
    
    def log_output(self, response: str, agent_name: Optional[str] = None) -> None:
        """
        Log LLM output with green color.
        
        Args:
            response: The LLM response
            agent_name: Name of the agent that received the response
        """
        if not self.enabled:
            return
            
        if agent_name:
            formatted_message = f"{self.OUTPUT_COLOR}[{agent_name}] OUTPUT: {response}{self.RESET_COLOR}"
        else:
            formatted_message = f"{self.OUTPUT_COLOR}OUTPUT: {response}{self.RESET_COLOR}"
        
        self.logger.info(formatted_message)
    
    def enable(self) -> None:
        """Enable LLM logging."""
        self.enabled = True
    
    def disable(self) -> None:
        """Disable LLM logging."""
        self.enabled = False
    
    def log_memory_retrieval(self, memory_content: str, agent_name: Optional[str] = None) -> None:
        """
        Log memory retrieval with purple color.
        
        Args:
            memory_content: The memory content being retrieved
            agent_name: Name of the agent retrieving memory
        """
        if not self.enabled:
            return
            
        if agent_name:
            formatted_message = f"{self.MEMORY_RETRIEVAL_COLOR}[{agent_name}] MEMORY RETRIEVAL: {memory_content}{self.RESET_COLOR}"
        else:
            formatted_message = f"{self.MEMORY_RETRIEVAL_COLOR}MEMORY RETRIEVAL: {memory_content}{self.RESET_COLOR}"
        
        self.logger.info(formatted_message)
    
    def log_memory_storage(self, memory_content: str, agent_name: Optional[str] = None) -> None:
        """
        Log memory storage with cyan color.
        
        Args:
            memory_content: The memory content being stored
            agent_name: Name of the agent storing memory
        """
        if not self.enabled:
            return
            
        if agent_name:
            formatted_message = f"{self.MEMORY_STORAGE_COLOR}[{agent_name}] MEMORY STORAGE: {memory_content}{self.RESET_COLOR}"
        else:
            formatted_message = f"{self.MEMORY_STORAGE_COLOR}MEMORY STORAGE: {memory_content}{self.RESET_COLOR}"
        
        self.logger.info(formatted_message)


# Global LLM logger instance
_llm_logger_instance: Optional[LLMLogger] = None


def get_llm_logger(name: str = "LLMLogger", enabled: bool = True) -> LLMLogger:
    """
    Get or create a global LLM logger instance.
    
    Args:
        name: Logger name
        enabled: Whether LLM logging is enabled
        
    Returns:
        LLMLogger instance
    """
    global _llm_logger_instance
    
    if _llm_logger_instance is None:
        _llm_logger_instance = LLMLogger(name, enabled)
    
    return _llm_logger_instance


# Convenience functions for quick logging
def log_llm_input(message: str, agent_name: Optional[str] = None) -> None:
    """Quick function to log LLM input."""
    logger = get_llm_logger()
    logger.log_input(message, agent_name)


def log_llm_output(response: str, agent_name: Optional[str] = None) -> None:
    """Quick function to log LLM output."""
    logger = get_llm_logger()
    logger.log_output(response, agent_name)


def log_memory_retrieval(memory_content: str, agent_name: Optional[str] = None) -> None:
    """Quick function to log memory retrieval."""
    logger = get_llm_logger()
    logger.log_memory_retrieval(memory_content, agent_name)


def log_memory_storage(memory_content: str, agent_name: Optional[str] = None) -> None:
    """Quick function to log memory storage."""
    logger = get_llm_logger()
    logger.log_memory_storage(memory_content, agent_name)
