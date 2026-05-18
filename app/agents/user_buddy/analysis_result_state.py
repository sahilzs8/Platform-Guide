"""Utilities for request-scoped SQL and visualization result state."""

from copy import deepcopy
from typing import Any, Dict, List, Optional

from app.utils.llm_cost import empty_cost_summary, merge_cost_summaries, normalize_cost_summary


MAX_CACHED_SQL_RESULTS = 20
MAX_CACHED_REQUEST_COSTS = 20
MAX_CACHED_SQL_OUTPUTS = 100


def _artifact_identity(item: Dict[str, Any]) -> str:
    for key in ("artifact_id", "query_id", "s3_key", "local_path", "filename"):
        value = item.get(key)
        if value:
            return f"{key}:{value}"
    return repr(sorted(item.items()))


def _merge_artifact_lists(
    existing_items: Optional[List[Dict[str, Any]]],
    new_items: Optional[List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    by_identity: Dict[str, Dict[str, Any]] = {}

    for raw_item in (existing_items or []) + (new_items or []):
        if not isinstance(raw_item, dict):
            continue

        identity = _artifact_identity(raw_item)
        if identity in by_identity:
            by_identity[identity].update(raw_item)
            continue

        normalized_item = dict(raw_item)
        by_identity[identity] = normalized_item
        merged.append(normalized_item)

    merged.sort(key=lambda item: item.get("created_at") or "")
    if len(merged) > MAX_CACHED_SQL_OUTPUTS:
        merged = merged[-MAX_CACHED_SQL_OUTPUTS:]
    return merged


def _extract_sql_outputs(result: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(result, dict):
        return []

    sql_result = result.get("sql_result")
    if not isinstance(sql_result, dict):
        return []

    sql_outputs = sql_result.get("sql_outputs")
    if isinstance(sql_outputs, list):
        normalized_outputs = [dict(item) for item in sql_outputs if isinstance(item, dict)]
        if normalized_outputs:
            return normalized_outputs

    result_path = sql_result.get("result_path")
    s3_key = sql_result.get("s3_key")
    if not result_path and not s3_key:
        return []

    result_summary = sql_result.get("result_summary") if isinstance(sql_result.get("result_summary"), dict) else {}
    output_file = {
        "query_id": sql_result.get("query_id"),
        "purpose": "final",
        "sql_query": sql_result.get("sql_query"),
        "filename": result_path.rsplit("/", 1)[-1] if isinstance(result_path, str) and result_path else None,
        "local_path": result_path,
        "s3_key": s3_key,
        "content_type": "text/csv",
        "row_count": result_summary.get("row_count"),
        "column_count": result_summary.get("column_count"),
        "columns": result_summary.get("columns"),
    }
    return [output_file]


def get_sql_outputs_for_request(
    state: Any,
    request_message_id: Optional[str],
) -> List[Dict[str, Any]]:
    if not request_message_id or state is None or not hasattr(state, "get"):
        return []

    by_request = state.get("_sql_outputs_by_request")
    if isinstance(by_request, dict):
        scoped_outputs = by_request.get(request_message_id)
        if isinstance(scoped_outputs, list):
            return [dict(item) for item in scoped_outputs if isinstance(item, dict)]

    last_sql_result = get_last_sql_result_for_request(state, request_message_id)
    return _extract_sql_outputs(last_sql_result)


def get_last_sql_result_for_request(
    state: Any,
    request_message_id: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Return the SQL result for the current request only.

    This function fails closed: if request_message_id is missing or cannot be
    matched, it returns None to avoid leaking stale analysis across turns.
    """
    if not request_message_id or state is None or not hasattr(state, "get"):
        return None

    by_request = state.get("_last_sql_result_by_request")
    if isinstance(by_request, dict):
        scoped_result = by_request.get(request_message_id)
        if isinstance(scoped_result, dict):
            return scoped_result

    last_sql_result = state.get("_last_sql_result")
    if not isinstance(last_sql_result, dict):
        return None

    legacy_request_id = (
        state.get("_last_sql_result_request_message_id")
        or last_sql_result.get("_request_message_id")
    )
    if legacy_request_id == request_message_id:
        return last_sql_result

    return None


def store_last_sql_result_for_request(
    state: Any,
    request_message_id: Optional[str],
    result: Dict[str, Any],
) -> None:
    """Persist SQL result in state with request scoping metadata."""
    if state is None or not hasattr(state, "__setitem__"):
        return

    stored_result = deepcopy(result) if isinstance(result, dict) else result

    # Keep legacy keys for backward compatibility while we migrate readers.
    state["_last_sql_result"] = stored_result
    state["_last_sql_result_request_message_id"] = request_message_id

    if not request_message_id:
        return

    by_request: Dict[str, Dict[str, Any]]
    if hasattr(state, "get") and isinstance(state.get("_last_sql_result_by_request"), dict):
        by_request = dict(state.get("_last_sql_result_by_request"))
    else:
        by_request = {}

    existing_outputs = get_sql_outputs_for_request(state, request_message_id)
    merged_outputs = _merge_artifact_lists(existing_outputs, _extract_sql_outputs(stored_result))

    if isinstance(stored_result, dict):
        sql_result = stored_result.get("sql_result")
        if isinstance(sql_result, dict):
            sql_result["sql_outputs"] = merged_outputs
        if merged_outputs:
            existing_output_files = (
                stored_result.get("output_files")
                if isinstance(stored_result.get("output_files"), list)
                else []
            )
            stored_result["output_files"] = _merge_artifact_lists(existing_output_files, merged_outputs)

    by_request[request_message_id] = stored_result

    while len(by_request) > MAX_CACHED_SQL_RESULTS:
        oldest_key = next(iter(by_request))
        by_request.pop(oldest_key, None)

    state["_last_sql_result_by_request"] = by_request
    outputs_by_request = (
        dict(state.get("_sql_outputs_by_request"))
        if hasattr(state, "get") and isinstance(state.get("_sql_outputs_by_request"), dict)
        else {}
    )
    outputs_by_request[request_message_id] = merged_outputs
    while len(outputs_by_request) > MAX_CACHED_SQL_RESULTS:
        oldest_key = next(iter(outputs_by_request))
        outputs_by_request.pop(oldest_key, None)
    state["_sql_outputs_by_request"] = outputs_by_request


def get_last_visualization_result_for_request(
    state: Any,
    request_message_id: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Return the visualization result for the current request only.

    This function fails closed: if request_message_id is missing or cannot be
    matched, it returns None to avoid leaking stale analysis across turns.
    """
    if not request_message_id or state is None or not hasattr(state, "get"):
        return None

    by_request = state.get("_last_visualization_result_by_request")
    if isinstance(by_request, dict):
        scoped_result = by_request.get(request_message_id)
        if isinstance(scoped_result, dict):
            return scoped_result

    last_visualization_result = state.get("_last_visualization_result")
    if not isinstance(last_visualization_result, dict):
        return None

    legacy_request_id = (
        state.get("_last_visualization_result_request_message_id")
        or last_visualization_result.get("_request_message_id")
    )
    if legacy_request_id == request_message_id:
        return last_visualization_result

    return None


def store_last_visualization_result_for_request(
    state: Any,
    request_message_id: Optional[str],
    result: Dict[str, Any],
) -> None:
    """Persist visualization result in state with request scoping metadata."""
    if state is None or not hasattr(state, "__setitem__"):
        return

    sanitized_result = dict(result)
    sanitized_result.pop("visualization", None)
    state["_last_visualization_result"] = sanitized_result
    state["_last_visualization_result_request_message_id"] = request_message_id

    if not request_message_id:
        return

    by_request: Dict[str, Dict[str, Any]]
    if hasattr(state, "get") and isinstance(state.get("_last_visualization_result_by_request"), dict):
        by_request = dict(state.get("_last_visualization_result_by_request"))
    else:
        by_request = {}

    existing_result = by_request.get(request_message_id)
    if isinstance(existing_result, dict):
        merged_result = deepcopy(existing_result)

        existing_charts = merged_result.get("visualizations", [])
        if not isinstance(existing_charts, list):
            existing_charts = []

        new_charts = result.get("visualizations", [])
        if not isinstance(new_charts, list):
            new_charts = []

        merged_charts = existing_charts + new_charts

        deduped_charts = []
        seen_titles = set()
        for chart in merged_charts:
            title = chart.get("title") if isinstance(chart, dict) else None
            if not title or title not in seen_titles:
                deduped_charts.append(chart)
                if title:
                    seen_titles.add(title)

        existing_status = merged_result.get("status")
        new_status = result.get("status")
        preserved_status = (
            "success" if existing_status == "success" else (new_status or existing_status)
        )

        merged_result.update(result)
        merged_result["status"] = preserved_status
        merged_result["visualizations"] = deduped_charts
        merged_result.pop("visualization", None)

        by_request[request_message_id] = merged_result
        state["_last_visualization_result"] = merged_result
    else:
        scoped_result = dict(result)
        scoped_result.pop("visualization", None)
        by_request[request_message_id] = scoped_result
        state["_last_visualization_result"] = scoped_result

    while len(by_request) > MAX_CACHED_SQL_RESULTS:
        oldest_key = next(iter(by_request))
        by_request.pop(oldest_key, None)

    state["_last_visualization_result_by_request"] = by_request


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
