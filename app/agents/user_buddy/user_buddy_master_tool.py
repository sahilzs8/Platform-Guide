"""
User Buddy Master Tool

This module contains the main User Buddy master tool function that wraps the User Buddy agent
with User Buddy plugin functionality for handling user communication and file management.
"""

from copy import deepcopy
from app.services.logging_service import get_logger
from typing import Dict, Any, Optional, List
from app.agents.user_buddy.main import UserBuddyRunner
from app.agents.user_buddy.user_buddy_plugins.user_buddy_plugin import UserBuddyPlugin
from app.agents.memory_plugins.memory_plugin import MemoryPlugin
from app.agents.memory_plugins.conversation_summary_plugin import ConversationSummaryPlugin
from app.agents.memory_plugins.hindsight_plugin import HindsightPlugin
from app.agents.user_buddy.analysis_result_state import (
    get_request_cost_for_request,
    get_last_sql_result_for_request,
    get_sql_outputs_for_request,
    get_last_visualization_result_for_request,
    merge_request_cost_for_request,
)
from app.utils.llm_cost import empty_cost_summary
import json
import uuid

logger = get_logger(__name__)


def _extract_sample_data(result_summary: Optional[Dict]) -> Optional[list]:
    """Extract sample_data from result_summary.sample_rows (may be JSON string or list)."""
    if not result_summary:
        return None
    sample_rows = result_summary.get("sample_rows")
    if sample_rows is None:
        return None
    if isinstance(sample_rows, str):
        try:
            return json.loads(sample_rows)
        except (json.JSONDecodeError, TypeError):
            return None
    if isinstance(sample_rows, list):
        return sample_rows
    return None


def _merge_recon_output_files_from_download_urls(
    llm_output_files: Optional[List[Dict[str, Any]]],
    download_urls: Dict[str, Dict[str, str]],
) -> List[Dict[str, Any]]:
    """
    Prefer server-side S3 metadata from _last_recon_result over LLM output_files
    for the same filename (avoids hallucinated keys). Preserve other LLM file entries.
    """
    if not download_urls:
        return list(llm_output_files or [])

    server_names = set(download_urls.keys())
    merged: List[Dict[str, Any]] = [
        dict(f)
        for f in (llm_output_files or [])
        if isinstance(f, dict) and f.get("filename") not in server_names
    ]
    for filename in sorted(download_urls.keys()):
        info = download_urls[filename]
        merged.append(
            {
                "filename": filename,
                "s3_key": info.get("s3_key", ""),
                "content_type": info.get("content_type", "application/octet-stream"),
            }
        )
    return merged


def _unwrap_sql_tool_response(raw_response: Dict[str, Any]) -> Dict[str, Any]:
    """Return the raw sql_agent_tool response whether it is direct or wrapped under `full`."""
    if not isinstance(raw_response, dict):
        return raw_response

    if "sql_result" in raw_response:
        return raw_response

    full_payload = raw_response.get("full")
    if isinstance(full_payload, dict):
        if "sql_result" in full_payload:
            return full_payload
        if "full" in full_payload and isinstance(full_payload["full"], dict):
            nested_payload = full_payload["full"]
            if "sql_result" in nested_payload:
                return nested_payload

    return raw_response


def _normalize_sql_outputs(sql_result: Dict[str, Any], raw_response: Dict[str, Any]) -> List[Dict[str, Any]]:
    sql_outputs = sql_result.get("sql_outputs")
    if isinstance(sql_outputs, list):
        normalized_outputs = [dict(item) for item in sql_outputs if isinstance(item, dict)]
        if normalized_outputs:
            return normalized_outputs

    output_files = raw_response.get("output_files")
    if isinstance(output_files, list):
        return [dict(item) for item in output_files if isinstance(item, dict)]

    return []


def _normalize_queries_executed(
    sql_result: Dict[str, Any],
    sql_outputs: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    outputs_by_query_id = {
        item.get("query_id"): item
        for item in sql_outputs
        if isinstance(item, dict) and item.get("query_id")
    }

    normalized_queries: List[Dict[str, Any]] = []
    seen_query_ids: set[str] = set()

    raw_queries = sql_result.get("queries_executed")
    if isinstance(raw_queries, list):
        for raw_query in raw_queries:
            if not isinstance(raw_query, dict):
                continue

            query = dict(raw_query)
            query_id = query.get("query_id")
            output_match = outputs_by_query_id.get(query_id) if query_id else None

            if output_match:
                query.setdefault("result_path", output_match.get("local_path"))
                query.setdefault("row_count", output_match.get("row_count"))
                query.setdefault("column_count", output_match.get("column_count"))
                query.setdefault("columns", output_match.get("columns"))
                query.setdefault("s3_key", output_match.get("s3_key"))
                query.setdefault("filename", output_match.get("filename"))
                query.setdefault("purpose", output_match.get("purpose"))

            if query_id:
                seen_query_ids.add(query_id)
            normalized_queries.append(query)

    for output in sql_outputs:
        if not isinstance(output, dict):
            continue

        query_id = output.get("query_id")
        if query_id and query_id in seen_query_ids:
            continue

        normalized_queries.append(
            {
                "sub_question": None,
                "sql_query": output.get("sql_query"),
                "query_id": query_id,
                "result_path": output.get("local_path"),
                "row_count": output.get("row_count"),
                "column_count": output.get("column_count"),
                "columns": output.get("columns"),
                "insight": None,
                "s3_key": output.get("s3_key"),
                "filename": output.get("filename"),
                "purpose": output.get("purpose"),
            }
        )
        if query_id:
            seen_query_ids.add(query_id)

    return normalized_queries


def _transform_sql_result_to_analysis_format(
    raw_response: Dict[str, Any],
    visualizations: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """
    Transform raw sql_agent_tool response into DataAnalystResponse-compatible format.
    """
    normalized_response = _unwrap_sql_tool_response(raw_response)
    if not isinstance(normalized_response, dict):
        return raw_response

    if "sql_result" not in normalized_response:
        return raw_response

    sql_result = normalized_response.get("sql_result") or {}
    sql_outputs = _normalize_sql_outputs(sql_result, normalized_response)
    queries_executed = _normalize_queries_executed(sql_result, sql_outputs)

    status = normalized_response.get("status", "")
    if status in {"success", "partial_success"}:
        status = "completed"
    elif status == "needs_clarification":
        status = "awaiting_user_input"
    elif status in {"failed", "error"}:
        status = "failed"

    primary_result_path = sql_result.get("primary_result_path") or sql_result.get("result_path")
    summary = sql_result.get("comment_to_user") or normalized_response.get("message", "")
    insight_items = [
        query.get("insight")
        for query in queries_executed
        if isinstance(query, dict) and query.get("insight")
    ]
    if not insight_items and sql_result.get("explanation"):
        insight_items = [sql_result.get("explanation")]

    transformed = {
        "status": status,
        "message": normalized_response.get("message", ""),
        "sql_query": sql_result.get("sql_query"),
        "sql_result_path": sql_result.get("result_path"),
        "primary_result_path": primary_result_path,
        "sql_result_summary": sql_result.get("result_summary"),
        "sample_data": _extract_sample_data(sql_result.get("result_summary")),
        "visualizations": visualizations,
        "sql_outputs": sql_outputs,
        "queries_executed": queries_executed,
        "result_tables": queries_executed,
        "output_files": normalized_response.get("output_files") or sql_outputs,
        "summary": summary or None,
        "insights": insight_items or None,
        "recommended_next_steps": None,
        "sql_result_s3_key": sql_result.get("s3_key"),
    }

    return transformed


def _merge_output_files(*collections: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    seen: set[str] = set()

    for collection in collections:
        for item in collection or []:
            if not isinstance(item, dict):
                continue
            identity = (
                item.get("artifact_id")
                or item.get("query_id")
                or item.get("s3_key")
                or item.get("local_path")
                or item.get("filename")
            )
            if not identity or identity in seen:
                continue
            seen.add(identity)
            merged.append(dict(item))

    return merged


async def user_buddy_master_tool(
    user_id: str,
    project_id: str,
    user_msg: str,
    group_id: str = "0",
    group_level_id: str = "500",
    user_id_int: int = None,
    chat_id_int: int = None,
    group_id_int: int = 0,
    group_level_id_int: int = 0,
    request_message_id: str = None
) -> Dict[str, Any]:
    """
    User Buddy Master Tool function that wraps the User Buddy agent with User Buddy plugin.
    """
    try:
        # BACKWARD COMPATIBILITY: If integer IDs not provided, convert from strings
        if user_id_int is None:
            user_id_int = hash(user_id) & 0x7FFFFFFF

        if chat_id_int is None:
            chat_id_int = hash(project_id) & 0x7FFFFFFF

        if group_id_int == 0 and group_id != "0":
            try:
                group_id_int = int(group_id)
            except ValueError:
                group_id_int = hash(group_id) & 0x7FFFFFFF

        if group_level_id_int == 0 and group_level_id != "0":
            try:
                group_level_id_int = int(group_level_id)
            except ValueError:
                group_level_id_int = hash(group_level_id) & 0x7FFFFFFF

        if not request_message_id or not str(request_message_id).strip():
            request_message_id = str(uuid.uuid4())

        logger.info(f"User Buddy Master Tool called - User: {user_id}, Project: {project_id}")
        logger.info(f"User message: {user_msg}")

        request_cost_summary = empty_cost_summary()
        request_total_cost_usd = 0.0
        request_missing_cost = False
        session_state = None

        # Create plugins
        user_buddy_plugin = UserBuddyPlugin(
            user_id=user_id,
            project_id=project_id,
            group_id=group_id,
            group_level_id=group_level_id,
            user_id_int=user_id_int,
            chat_id_int=chat_id_int,
            group_id_int=group_id_int,
            group_level_id_int=group_level_id_int,
            request_message_id=request_message_id
        )
        conversation_summary_plugin = ConversationSummaryPlugin(user_id=user_id, project_id=project_id)
        memory_plugin = MemoryPlugin(user_id=user_id, project_id=project_id)
        hindsight_plugin = HindsightPlugin(user_id=user_id, project_id=project_id, reflect_interval=5)

        logger.info(f"Created User Buddy, ConversationSummary, Memory, and Hindsight plugins for user {user_id}")

        # Create runner
        user_buddy_runner = UserBuddyRunner(
            user_id=user_id,
            plugins=[user_buddy_plugin, conversation_summary_plugin, memory_plugin, hindsight_plugin],
            project_id=project_id
        )
        logger.info("Created User Buddy agent runner")

        input_data = {
            "user_id": user_id,
            "project_id": project_id,
            "user_request": user_msg
        }

        logger.info(f"Prepared input data for User Buddy agent: user_id={user_id}, project_id={project_id}")

        # Run agent
        user_buddy_result = await user_buddy_runner.user_buddy(
            input_data=input_data,
            session_id=project_id
        )

        # Resolve cost
        try:
            session = await user_buddy_runner.get_or_create_session(user_id, project_id)
            session_state = session.state if session and hasattr(session, "state") else None
            if session_state is not None and hasattr(session_state, "__setitem__"):
                request_cost_summary = merge_request_cost_for_request(
                    state=session_state,
                    request_message_id=request_message_id,
                    incremental_cost_summary=getattr(user_buddy_runner, "last_run_cost_summary", None),
                )
            else:
                request_cost_summary = get_request_cost_for_request(
                    state=session_state,
                    request_message_id=request_message_id,
                )
        except Exception as cost_error:
            logger.warning(f"[UserBuddy] Failed to resolve request cost: {cost_error}")
            request_cost_summary = empty_cost_summary()

        if user_buddy_result and user_buddy_result.agent_response:
            logger.info(f"User Buddy agent completed successfully for user ID {user_id}")

            response = user_buddy_result.agent_response
            analysis_result = response.analysis_result
            visualizations = response.visualizations

            if isinstance(analysis_result, str):
                try:
                    analysis_result = json.loads(analysis_result)
                except json.JSONDecodeError:
                    logger.warning("Failed to parse analysis_result string as JSON")

            if isinstance(visualizations, str):
                try:
                    visualizations = json.loads(visualizations)
                except json.JSONDecodeError:
                    logger.warning("Failed to parse visualizations string as JSON")

            response.analysis_result = analysis_result
            response.visualizations = visualizations

            # Retrieve authoritative sql/visualization state
            last_sql_result = None
            sql_outputs = []
            last_visualization_result = None
            try:
                if session_state is None:
                    session = await user_buddy_runner.get_or_create_session(user_id, project_id)
                    session_state = session.state if session and hasattr(session, "state") else None
                last_sql_result = get_last_sql_result_for_request(
                    state=session_state,
                    request_message_id=request_message_id,
                )
                sql_outputs = get_sql_outputs_for_request(
                    state=session_state,
                    request_message_id=request_message_id,
                )
                last_visualization_result = get_last_visualization_result_for_request(
                    state=session_state,
                    request_message_id=request_message_id,
                )
            except Exception as e:
                logger.warning(f"[UserBuddy] Failed to retrieve request-scoped state: {e}")

            if isinstance(last_visualization_result, dict) and "visualizations" in last_visualization_result:
                visualizations = last_visualization_result.get("visualizations")
                response.visualizations = visualizations
                if isinstance(analysis_result, dict):
                    analysis_result["visualizations"] = visualizations

            if last_sql_result and isinstance(last_sql_result, dict) and "sql_result" in last_sql_result:
                sql_result_auth = last_sql_result["sql_result"]
                if isinstance(sql_result_auth, dict) and isinstance(analysis_result, dict):
                    target = analysis_result
                    if "full" in analysis_result and isinstance(analysis_result["full"], dict):
                        target = analysis_result["full"]
                    for key in ("result_path", "s3_key", "sql_query", "result_summary", "explanation", "comment_to_user", "execution_success", "approval_status"):
                        if key not in target and key in sql_result_auth:
                            target[key] = sql_result_auth[key]
                    if sql_outputs:
                        target["sql_outputs"] = sql_outputs

            if sql_outputs and isinstance(analysis_result, dict):
                target = analysis_result["full"] if isinstance(analysis_result.get("full"), dict) else analysis_result
                target["sql_outputs"] = sql_outputs

            response.output_files = _merge_output_files(response.output_files, sql_outputs)

            analysis_result_for_api = analysis_result
            authoritative_sql_payload = None
            if last_sql_result and isinstance(last_sql_result, dict) and "sql_result" in last_sql_result:
                authoritative_sql_payload = deepcopy(last_sql_result)
            elif isinstance(analysis_result, dict):
                unwrapped_analysis = _unwrap_sql_tool_response(analysis_result)
                if isinstance(unwrapped_analysis, dict) and "sql_result" in unwrapped_analysis:
                    authoritative_sql_payload = deepcopy(unwrapped_analysis)

            if authoritative_sql_payload and isinstance(authoritative_sql_payload.get("sql_result"), dict):
                authoritative_sql_payload["sql_result"]["sql_outputs"] = sql_outputs
                authoritative_sql_payload["output_files"] = _merge_output_files(
                    authoritative_sql_payload.get("output_files"),
                    response.output_files,
                )
                analysis_result_for_api = _transform_sql_result_to_analysis_format(
                    authoritative_sql_payload,
                    visualizations=visualizations,
                )

            result = {
                "user_id": user_id,
                "project_id": project_id,
                "user_msg": user_msg,
                "message_to_user": response.message_to_user,
                "status": response.status,
                "task_breakdown": response.task_breakdown,
                "task_summary": response.task_summary,
                "questions_to_user": response.questions_to_user,
                "analysis_result": analysis_result_for_api,
                "visualizations": visualizations,
                "recon_completed": response.recon_completed,
                "output_files": response.output_files,
                "navigation_steps": response.navigation_steps,
                "related_topics": response.related_topics,
            }

            # Auto-set recon_completed from output_files if agent forgot to set it
            if response.output_files:
                has_recon_report = any(
                    f.get("filename") == "recon_report.md"
                    for f in response.output_files
                    if isinstance(f, dict)
                )
                if has_recon_report and not response.recon_completed:
                    result["recon_completed"] = True

            # Retrieve recon state
            download_urls = {}

            if result.get("recon_completed") and session_state and hasattr(session_state, "get"):
                last_recon = session_state.get("_last_recon_result")
                if isinstance(last_recon, dict):
                    recon_msg_id = last_recon.get("request_message_id")
                    if recon_msg_id and recon_msg_id == request_message_id:
                        download_urls = last_recon.get("download_urls", {})

            if not download_urls:
                for f in (response.output_files or []):
                    if isinstance(f, dict) and f.get("s3_key"):
                        download_urls[f["filename"]] = {
                            "s3_key": f["s3_key"],
                            "content_type": f.get("content_type", "application/octet-stream")
                        }

            result["output_files"] = _merge_recon_output_files_from_download_urls(
                response.output_files,
                download_urls,
            )

            if result.get("output_files"):
                has_sql_deliverables = any(
                    isinstance(f, dict)
                    and f.get("filename") in ("reconciliation_summary.csv", "reconciliation_result.csv")
                    for f in result["output_files"]
                )
                if has_sql_deliverables and not result.get("recon_completed"):
                    result["recon_completed"] = True

        else:
            logger.warning(f"User Buddy agent returned no result for user {user_id}")
            result = {
                "user_id": user_id,
                "project_id": project_id,
                "user_msg": user_msg,
                "message_to_user": "User Buddy operation failed - no result from agent",
                "status": "failed",
                "task_breakdown": [],
                "task_summary": "User Buddy operation failed - no result from agent",
                "questions_to_user": ["No response received from User Buddy agent"]
            }

        logger.info(f"User Buddy Master Tool completed for user {user_id}")
        return result

    except Exception as e:
        logger.error(f"User Buddy Master Tool error: {str(e)}", exc_info=True)
        return {
            "user_id": user_id,
            "project_id": project_id,
            "user_msg": user_msg,
            "message_to_user": f"User Buddy operation failed: {str(e)}",
            "status": "error",
            "task_breakdown": [],
            "task_summary": f"User Buddy operation failed: {str(e)}",
            "questions_to_user": [f"Error details: {str(e)}"]
        }
