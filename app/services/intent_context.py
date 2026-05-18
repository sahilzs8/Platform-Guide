"""
Intent Context Management

This module provides ContextVar-based storage for detected intent/complexity.
ContextVar ensures thread-safe and async-safe isolation of intent data across
different concurrent requests.
"""

from contextvars import ContextVar
from typing import Optional, Literal
from app.services.logging_service import get_logger

logger = get_logger(__name__)

# Type alias for complexity levels
ComplexityLevel = Literal["simple", "complex", "very_complex"]

# ContextVar to store the detected intent/complexity
# Default value is None, which means no intent has been set
_intent_context: ContextVar[Optional[ComplexityLevel]] = ContextVar(
    "intent_context", default=None
)


def set_intent(complexity: ComplexityLevel) -> None:
    """
    Set the detected intent/complexity in the current context.
    
    Args:
        complexity: The detected complexity level ("simple", "complex", or "very_complex")
    """
    _intent_context.set(complexity)
    logger.info(f"[Intent Context] Set intent to: {complexity}")


def get_intent() -> ComplexityLevel:
    """
    Get the detected intent/complexity from the current context.
    
    Returns:
        The complexity level, or "simple" as default if not set
    """
    intent = _intent_context.get()
    if intent is None:
        logger.debug("[Intent Context] No intent set, defaulting to 'simple'")
        return "simple"
    logger.info(f"[Intent Context] Get intent: {intent}")
    return intent


def clear_intent() -> None:
    """
    Clear the intent from the current context.
    This is useful for testing or cleanup scenarios.
    """
    _intent_context.set(None)
    logger.debug("[Intent Context] Cleared intent")


def has_intent() -> bool:
    """
    Check if an intent has been set in the current context.
    
    Returns:
        True if intent is set, False otherwise
    """
    return _intent_context.get() is not None

