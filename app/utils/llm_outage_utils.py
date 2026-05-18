"""
LLM Outage Detection & Queue Publishing Utilities

Shared helpers for detecting LLM provider outages and publishing
failure/outage events to the chat service queue.
"""

import uuid
from datetime import datetime, timezone
from typing import Iterator, Optional

from app.core.message_queue.factory import get_message_queue
from app.agents.governance_agent.entities.chat_service_message import (
    ChatServiceMessage,
    EventType,
    MessageTypeEnum,
    MessageContentType,
    MessageContent,
    ChatServiceData,
)
from app.services.logging_service import get_logger

try:
    import litellm
except ImportError:  # pragma: no cover - dependency is expected in runtime
    litellm = None

try:
    import anthropic as _anthropic_lib
except ImportError:  # pragma: no cover
    _anthropic_lib = None

logger = get_logger(__name__)

LLM_OUTAGE_USER_MESSAGE = (
    "Our LLM provider is currently unavailable. Please try again in a few minutes."
)

LLM_OUTAGE_MESSAGE_HINTS = (
    "timed out",
    "timeout",
    "connection error",
    "connection reset",
    "connection refused",
    "failed to connect",
    "server disconnected",
    "service unavailable",
    "temporarily unavailable",
    "internal server error",
    "bad gateway",
    "gateway timeout",
    # Anthropic-specific
    "overloaded",
    # Numeric status code strings
    "502",
    "503",
    "504",
)

LLM_RATE_LIMIT_HINTS = (
    "rate limit",
    "too many requests",
    "429",
)


def iter_exception_chain(error: BaseException) -> Iterator[BaseException]:
    """Yield an exception and its cause/context chain once each."""
    visited = set()
    stack = [error]
    while stack:
        current = stack.pop()
        if current is None:
            continue
        current_id = id(current)
        if current_id in visited:
            continue
        visited.add(current_id)
        yield current

        cause = getattr(current, "__cause__", None)
        context = getattr(current, "__context__", None)
        if cause is not None:
            stack.append(cause)
        if context is not None and context is not cause:
            stack.append(context)


def extract_exception_status_code(error: BaseException) -> Optional[int]:
    """Best-effort extraction of HTTP/status code from exception objects."""
    for attr in ("status_code", "http_status", "exception_status_code"):
        raw_value = getattr(error, attr, None)
        if raw_value is None:
            continue
        try:
            return int(raw_value)
        except (TypeError, ValueError):
            continue

    response = getattr(error, "response", None)
    if response is None:
        return None

    for attr in ("status_code", "status"):
        raw_value = getattr(response, attr, None)
        if raw_value is None:
            continue
        try:
            return int(raw_value)
        except (TypeError, ValueError):
            continue

    return None


def is_llm_outage_exception(error: BaseException) -> bool:
    """Return True for infrastructure/provider outages (not pure rate limiting)."""
    if error is None:
        return False

    has_outage_signal = False
    has_rate_limit_signal = False

    for current in iter_exception_chain(error):
        message = str(current).lower()
        class_name = current.__class__.__name__.lower()
        status_code = extract_exception_status_code(current)

        if status_code == 429:
            has_rate_limit_signal = True
        elif status_code is not None and status_code >= 500:
            has_outage_signal = True

        if "ratelimit" in class_name or any(hint in message for hint in LLM_RATE_LIMIT_HINTS):
            has_rate_limit_signal = True

        if any(
            hint in class_name
            for hint in ("timeout", "connectionerror", "serviceunavailable", "internalservererror", "overloadederror")
        ):
            has_outage_signal = True

        if any(hint in message for hint in LLM_OUTAGE_MESSAGE_HINTS):
            has_outage_signal = True

        # litellm-specific exception classes
        if litellm is not None:
            rate_limit_cls = getattr(litellm, "RateLimitError", None)
            if rate_limit_cls and isinstance(current, rate_limit_cls):
                has_rate_limit_signal = True

            outage_class_names = (
                "Timeout",
                "APIConnectionError",
                "ServiceUnavailableError",
                "InternalServerError",
            )
            for class_name_candidate in outage_class_names:
                outage_cls = getattr(litellm, class_name_candidate, None)
                if outage_cls and isinstance(current, outage_cls):
                    has_outage_signal = True
                    break

        # anthropic-specific exception classes
        if _anthropic_lib is not None:
            rate_limit_cls = getattr(_anthropic_lib, "RateLimitError", None)
            if rate_limit_cls and isinstance(current, rate_limit_cls):
                has_rate_limit_signal = True

            anthropic_outage_classes = (
                "OverloadedError",
                "InternalServerError",
                "APIConnectionError",
                "APITimeoutError",
            )
            for class_name_candidate in anthropic_outage_classes:
                outage_cls = getattr(_anthropic_lib, class_name_candidate, None)
                if outage_cls and isinstance(current, outage_cls):
                    has_outage_signal = True
                    break

    if has_outage_signal:
        return True
    if has_rate_limit_signal:
        return False
    return False


async def publish_failure_message(
    user_id_int: int,
    chat_id_int: int,
    group_id_int: int,
    group_level_id_int: int,
    error_message: str,
    request_message_id: str = None,
    total_cost_usd: float = 0.0,
    missing_cost: bool = False,
) -> None:
    """Publish FAILURE message to chat service queue.

    Args:
        user_id_int: User ID (integer for governance)
        chat_id_int: Chat ID (integer for governance)
        group_id_int: Group ID (integer for governance)
        group_level_id_int: Group level ID (integer for governance)
        error_message: User-friendly error message
        request_message_id: Original request message ID to echo back
    """
    try:
        message_contents = []
        current_timestamp = datetime.now(timezone.utc)

        # Always include TEXT with error message
        message_contents.append(
            MessageContent(
                type=MessageContentType.TEXT,
                value=error_message,
                timestamp=current_timestamp
            )
        )

        # Create chat service message with FAILURE event
        emitted_total_cost_usd = round(float(total_cost_usd or 0.0), 6)
        chat_msg = ChatServiceMessage(
            user_id=user_id_int,
            group_id=group_id_int,
            group_level_id=group_level_id_int,
            chat_id=chat_id_int,
            message_id=request_message_id or str(uuid.uuid4()),
            event=EventType.FAILURE,  # Always FAILURE for errors
            status="failure",  # Always "failure" for errors
            data=ChatServiceData(
                message_type=MessageTypeEnum.RESPONSE,
                message=message_contents,
                timestamp=current_timestamp
            ),
            total_cost_usd=emitted_total_cost_usd,
            missing_cost=bool(missing_cost),
        )

        # Publish to chat service queue
        queue = get_message_queue()
        await queue.publish(
            "governance:chat_service",
            chat_msg.model_dump(mode="json")
        )

        logger.info(
            f"Published FAILURE event (message_id={chat_msg.message_id}, "
            f"total_cost_usd={chat_msg.total_cost_usd}, missing_cost={chat_msg.missing_cost})"
        )

    except Exception as e:
        logger.error(f"Failed to publish FAILURE message: {e}", exc_info=True)
        # Don't raise - avoid cascading failures


async def publish_llm_outage_message(
    user_id_int: int,
    chat_id_int: int,
    group_id_int: int,
    group_level_id_int: int,
    request_message_id: str = None,
    total_cost_usd: float = 0.0,
    missing_cost: bool = False,
) -> None:
    """Publish LLM_OUTAGE message to chat service queue."""
    try:
        current_timestamp = datetime.now(timezone.utc)
        emitted_total_cost_usd = round(float(total_cost_usd or 0.0), 6)
        message_contents = [
            MessageContent(
                type=MessageContentType.TEXT,
                value=LLM_OUTAGE_USER_MESSAGE,
                timestamp=current_timestamp,
            )
        ]

        chat_msg = ChatServiceMessage(
            user_id=user_id_int,
            group_id=group_id_int,
            group_level_id=group_level_id_int,
            chat_id=chat_id_int,
            message_id=request_message_id or str(uuid.uuid4()),
            event=EventType.LLM_OUTAGE,
            status="failure",
            data=ChatServiceData(
                message_type=MessageTypeEnum.RESPONSE,
                message=message_contents,
                timestamp=current_timestamp,
            ),
            total_cost_usd=emitted_total_cost_usd,
            missing_cost=bool(missing_cost),
        )

        queue = get_message_queue()
        await queue.publish(
            "governance:chat_service",
            chat_msg.model_dump(mode="json"),
        )

        logger.info(
            f"Published LLM_OUTAGE event (message_id={chat_msg.message_id}, "
            f"total_cost_usd={chat_msg.total_cost_usd}, missing_cost={chat_msg.missing_cost})"
        )

    except Exception as e:
        logger.error(f"Failed to publish LLM_OUTAGE message: {e}", exc_info=True)
        # Don't raise - avoid cascading failures
