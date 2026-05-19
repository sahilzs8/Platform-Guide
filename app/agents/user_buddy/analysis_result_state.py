"""Utilities for request-scoped LLM cost tracking."""

from typing import Any, Dict, Optional

from app.utils.llm_cost import empty_cost_summary, merge_cost_summaries, normalize_cost_summary

MAX_CACHED_REQUEST_COSTS = 20


def get_request_cost_for_request(
    state: Any,
    request_message_id: Optional[str],
) -> Dict[str, Any]:
    """Return accumulated request cost summary for the current request only."""
    default_summary = empty_cost_summary()
    if not request_message_id or state is None or not hasattr(state, "get"):
        return default_summary

    by_request = state.get("_request_cost_by_request")
    if isinstance(by_request, dict):
        scoped_summary = by_request.get(request_message_id)
        if isinstance(scoped_summary, dict):
            return normalize_cost_summary(scoped_summary)

    legacy_summary = state.get("_request_cost_summary")
    legacy_request_id = state.get("_request_cost_request_message_id")
    if isinstance(legacy_summary, dict) and legacy_request_id == request_message_id:
        return normalize_cost_summary(legacy_summary)

    return default_summary


def merge_request_cost_for_request(
    state: Any,
    request_message_id: Optional[str],
    incremental_cost_summary: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Merge incremental cost summary into request-scoped aggregate."""
    if state is None or not hasattr(state, "__setitem__") or not request_message_id:
        return empty_cost_summary()

    if not isinstance(incremental_cost_summary, dict):
        return get_request_cost_for_request(state, request_message_id)

    existing_summary = get_request_cost_for_request(state, request_message_id)
    merged_summary = merge_cost_summaries(existing_summary, incremental_cost_summary)

    by_request: Dict[str, Dict[str, Any]]
    if hasattr(state, "get") and isinstance(state.get("_request_cost_by_request"), dict):
        by_request = dict(state.get("_request_cost_by_request"))
    else:
        by_request = {}

    by_request[request_message_id] = merged_summary
    while len(by_request) > MAX_CACHED_REQUEST_COSTS:
        oldest_key = next(iter(by_request))
        by_request.pop(oldest_key, None)

    state["_request_cost_by_request"] = by_request
    state["_request_cost_summary"] = merged_summary
    state["_request_cost_request_message_id"] = request_message_id

    return merged_summary
