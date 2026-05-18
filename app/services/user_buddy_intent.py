"""
UserBuddy Intent Detection Helper

This module centralizes intent/complexity detection for UserBuddy requests.
Keeping it outside `user_buddy_master_tool` makes the master tool cleaner and
allows intent detection to be toggled on/off at a single call site.
"""

from __future__ import annotations

import os
from typing import Any, Dict

from app.services.intent_context import set_intent
from app.services.intent_detection_service import IntentDetectionService
from app.services.logging_service import get_logger

logger = get_logger(__name__)


def _intent_detection_enabled() -> bool:
    """Return True if intent detection is enabled (default: enabled)."""
    raw = (os.getenv("USER_BUDDY_INTENT_DETECTION_ENABLED") or "true").strip().lower()
    return raw in {"1", "true", "yes", "y", "on"}


async def detect_and_set_user_buddy_intent(
    *,
    user_msg: str,
    user_id: str,
    run_id: str,
) -> Dict[str, Any]:
    """
    Detect complexity for UserBuddy and set it in ContextVar via `set_intent()`.

    This MUST be called before `get_user_buddy_agent()` is created/executed so
    the agent can read the intent from `get_intent()`.
    """
    if not _intent_detection_enabled():
        set_intent("simple")
        logger.info("[UserBuddy Intent] Intent detection disabled; defaulting to 'simple'")
        return {"complexity": "simple", "confidence": 1.0, "reason": "disabled"}

    intent_service = IntentDetectionService()
    try:
        detection_result = await intent_service.detect_complexity(
            user_msg,
            agent_name=None,
            user_id=user_id,
            run_id=run_id,
        )
        complexity = detection_result.get("complexity", "simple")
        confidence = float(detection_result.get("confidence", 1.0))

        logger.info(
            f"[UserBuddy Intent] Detected complexity: {complexity} (confidence: {confidence:.2f})"
        )
        set_intent(complexity)
        return detection_result
    except Exception as e:
        logger.warning(
            f"[UserBuddy Intent] Intent detection failed: {str(e)}, defaulting to 'simple' complexity"
        )
        set_intent("simple")
        return {"complexity": "simple", "confidence": 0.5, "reason": f"error: {str(e)}"}


