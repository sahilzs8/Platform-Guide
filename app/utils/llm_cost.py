"""Utilities for extracting and aggregating LLM token usage and cost."""

from __future__ import annotations

from typing import Any, Dict, Optional

from litellm import cost_per_token

from app.services.logging_service import get_logger

logger = get_logger(__name__)


def empty_cost_summary() -> Dict[str, Any]:
    """Return a normalized empty cost summary."""
    return {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "cost_usd": 0.0,
        "missing_cost": False,
        "model": None,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
    }


def _to_non_negative_int(value: Any) -> int:
    """Convert arbitrary numeric-like value to a non-negative int."""
    try:
        parsed = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def _safe_float(value: Any) -> float:
    """Convert value to float with fail-safe default."""
    try:
        parsed = float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return parsed if parsed > 0 else 0.0


def _normalize_model_name(value: Any) -> Optional[str]:
    """Normalize model name to a non-empty string."""
    if value is None:
        return None
    model = str(value).strip()
    return model or None


def normalize_cost_summary(summary: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Normalize an arbitrary cost summary payload."""
    normalized = empty_cost_summary()
    if not isinstance(summary, dict):
        return normalized

    normalized["input_tokens"] = _to_non_negative_int(summary.get("input_tokens"))
    normalized["output_tokens"] = _to_non_negative_int(summary.get("output_tokens"))
    normalized["cache_creation_input_tokens"] = _to_non_negative_int(
        summary.get("cache_creation_input_tokens")
    )
    normalized["cache_read_input_tokens"] = _to_non_negative_int(
        summary.get("cache_read_input_tokens")
    )

    total_tokens = _to_non_negative_int(summary.get("total_tokens"))
    if total_tokens <= 0:
        total_tokens = (
            normalized["input_tokens"]
            + normalized["output_tokens"]
            + normalized["cache_creation_input_tokens"]
            + normalized["cache_read_input_tokens"]
        )
    normalized["total_tokens"] = total_tokens

    normalized["cost_usd"] = _safe_float(summary.get("cost_usd"))
    normalized["missing_cost"] = bool(summary.get("missing_cost", False))
    normalized["model"] = _normalize_model_name(summary.get("model"))

    return normalized


def merge_cost_summaries(
    base_summary: Optional[Dict[str, Any]],
    increment_summary: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Merge two cost summaries by summing usage and cost."""
    base = normalize_cost_summary(base_summary)
    increment = normalize_cost_summary(increment_summary)

    merged = empty_cost_summary()
    merged["input_tokens"] = base["input_tokens"] + increment["input_tokens"]
    merged["output_tokens"] = base["output_tokens"] + increment["output_tokens"]
    merged["cache_creation_input_tokens"] = (
        base["cache_creation_input_tokens"] + increment["cache_creation_input_tokens"]
    )
    merged["cache_read_input_tokens"] = (
        base["cache_read_input_tokens"] + increment["cache_read_input_tokens"]
    )
    merged["total_tokens"] = (
        base["total_tokens"] + increment["total_tokens"]
    )
    merged["cost_usd"] = base["cost_usd"] + increment["cost_usd"]
    merged["missing_cost"] = bool(base["missing_cost"] or increment["missing_cost"])

    base_model = base.get("model")
    increment_model = increment.get("model")
    if base_model and increment_model:
        merged["model"] = base_model if base_model == increment_model else "multiple"
    else:
        merged["model"] = base_model or increment_model

    return merged


def _compute_cost_usd(
    *,
    model: Optional[str],
    input_tokens: int,
    output_tokens: int,
    cache_creation_input_tokens: int = 0,
    cache_read_input_tokens: int = 0,
) -> Dict[str, Any]:
    """Compute USD cost using LiteLLM pricing tables."""
    if (
        input_tokens
        + output_tokens
        + cache_creation_input_tokens
        + cache_read_input_tokens
        <= 0
    ):
        return {"cost_usd": 0.0, "missing_cost": False}

    if not model:
        return {"cost_usd": 0.0, "missing_cost": True}

    try:
        prompt_cost_usd, completion_cost_usd = cost_per_token(
            model=model,
            prompt_tokens=input_tokens,
            completion_tokens=output_tokens,
            cache_creation_input_tokens=cache_creation_input_tokens,
            cache_read_input_tokens=cache_read_input_tokens,
        )
        total_cost = _safe_float(prompt_cost_usd) + _safe_float(completion_cost_usd)
        return {"cost_usd": total_cost, "missing_cost": False}
    except Exception as exc:
        logger.warning(
            "[LLM Cost] Failed to compute pricing for model=%s: %s",
            model,
            exc,
        )
        return {"cost_usd": 0.0, "missing_cost": True}


def _build_cost_summary(
    *,
    model: Optional[str],
    input_tokens: int,
    output_tokens: int,
    total_tokens: Optional[int] = None,
    cache_creation_input_tokens: int = 0,
    cache_read_input_tokens: int = 0,
) -> Dict[str, Any]:
    """Create normalized cost summary from raw usage values."""
    input_tokens = _to_non_negative_int(input_tokens)
    output_tokens = _to_non_negative_int(output_tokens)
    cache_creation_input_tokens = _to_non_negative_int(cache_creation_input_tokens)
    cache_read_input_tokens = _to_non_negative_int(cache_read_input_tokens)

    resolved_total_tokens = _to_non_negative_int(total_tokens)
    if resolved_total_tokens <= 0:
        resolved_total_tokens = (
            input_tokens
            + output_tokens
            + cache_creation_input_tokens
            + cache_read_input_tokens
        )

    model_name = _normalize_model_name(model)
    cost_result = _compute_cost_usd(
        model=model_name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_creation_input_tokens=cache_creation_input_tokens,
        cache_read_input_tokens=cache_read_input_tokens,
    )

    return normalize_cost_summary(
        {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": resolved_total_tokens,
            "cache_creation_input_tokens": cache_creation_input_tokens,
            "cache_read_input_tokens": cache_read_input_tokens,
            "cost_usd": cost_result["cost_usd"],
            "missing_cost": cost_result["missing_cost"],
            "model": model_name,
        }
    )


def _resolve_model_from_event(
    event: Any,
    fallback_model: Optional[str] = None,
) -> Optional[str]:
    """Resolve model using required precedence for ADK events.

    Resolution order:
    1. event.model_version
    2. event.custom_metadata.model_version
    3. explicit fallback_model
    """
    model_version = _normalize_model_name(getattr(event, "model_version", None))
    if model_version:
        return model_version

    custom_metadata = getattr(event, "custom_metadata", None)
    if isinstance(custom_metadata, dict):
        custom_model_version = _normalize_model_name(custom_metadata.get("model_version"))
        if custom_model_version:
            return custom_model_version

    return _normalize_model_name(fallback_model)


def extract_adk_event_cost_summary(
    event: Any,
    fallback_model: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Extract a normalized cost summary from an ADK event.

    Token extraction order:
    1. event.usage_metadata (prompt_token_count / candidates_token_count / total_token_count)
    2. event.custom_metadata.opik_usage (prompt_tokens / completion_tokens / total_tokens)
    """
    if event is None:
        return None

    model = _resolve_model_from_event(event, fallback_model=fallback_model)

    usage_metadata = getattr(event, "usage_metadata", None)
    if usage_metadata is not None:
        prompt_tokens = _to_non_negative_int(
            getattr(usage_metadata, "prompt_token_count", None)
        )
        completion_tokens = _to_non_negative_int(
            getattr(usage_metadata, "candidates_token_count", None)
        )
        total_tokens = _to_non_negative_int(
            getattr(usage_metadata, "total_token_count", None)
        )

        if prompt_tokens > 0 or completion_tokens > 0 or total_tokens > 0:
            return _build_cost_summary(
                model=model,
                input_tokens=prompt_tokens,
                output_tokens=completion_tokens,
                total_tokens=total_tokens,
            )

    custom_metadata = getattr(event, "custom_metadata", None)
    if isinstance(custom_metadata, dict):
        opik_usage = custom_metadata.get("opik_usage")
        if isinstance(opik_usage, dict):
            prompt_tokens = _to_non_negative_int(opik_usage.get("prompt_tokens"))
            completion_tokens = _to_non_negative_int(opik_usage.get("completion_tokens"))
            total_tokens = _to_non_negative_int(opik_usage.get("total_tokens"))
            cache_creation_input_tokens = _to_non_negative_int(
                opik_usage.get("cache_creation_input_tokens")
            )
            cache_read_input_tokens = _to_non_negative_int(
                opik_usage.get("cache_read_input_tokens")
            )

            if (
                prompt_tokens > 0
                or completion_tokens > 0
                or total_tokens > 0
                or cache_creation_input_tokens > 0
                or cache_read_input_tokens > 0
            ):
                return _build_cost_summary(
                    model=model,
                    input_tokens=prompt_tokens,
                    output_tokens=completion_tokens,
                    total_tokens=total_tokens,
                    cache_creation_input_tokens=cache_creation_input_tokens,
                    cache_read_input_tokens=cache_read_input_tokens,
                )

    return None


def extract_foundry_response_cost_summary(
    response: Any,
    fallback_model: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Extract a normalized cost summary from Anthropic Foundry response."""
    if response is None:
        return None

    usage = getattr(response, "usage", None)
    if usage is None:
        return None

    model = _normalize_model_name(getattr(response, "model", None))
    if not model:
        model = _normalize_model_name(fallback_model)

    input_tokens = _to_non_negative_int(getattr(usage, "input_tokens", None))
    output_tokens = _to_non_negative_int(getattr(usage, "output_tokens", None))
    cache_creation_input_tokens = _to_non_negative_int(
        getattr(usage, "cache_creation_input_tokens", None)
    )
    cache_read_input_tokens = _to_non_negative_int(
        getattr(usage, "cache_read_input_tokens", None)
    )

    if (
        input_tokens <= 0
        and output_tokens <= 0
        and cache_creation_input_tokens <= 0
        and cache_read_input_tokens <= 0
    ):
        return None

    total_tokens = (
        input_tokens
        + output_tokens
        + cache_creation_input_tokens
        + cache_read_input_tokens
    )

    return _build_cost_summary(
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        cache_creation_input_tokens=cache_creation_input_tokens,
        cache_read_input_tokens=cache_read_input_tokens,
    )
