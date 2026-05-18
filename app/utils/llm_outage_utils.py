"""
LLM Outage Detection Utilities

Shared helpers for detecting LLM provider outages.
"""

from typing import Iterator, Optional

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
    """No-op stub — queue publishing removed."""
    logger.warning(
        f"publish_failure_message called but queue publishing is not configured "
        f"(chat_id={chat_id_int}, message_id={request_message_id})"
    )


async def publish_llm_outage_message(
    user_id_int: int,
    chat_id_int: int,
    group_id_int: int,
    group_level_id_int: int,
    request_message_id: str = None,
    total_cost_usd: float = 0.0,
    missing_cost: bool = False,
) -> None:
    """No-op stub — queue publishing removed."""
    logger.warning(
        f"publish_llm_outage_message called but queue publishing is not configured "
        f"(chat_id={chat_id_int}, message_id={request_message_id})"
    )
