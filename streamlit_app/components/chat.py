"""
Chat interface component for conversational interaction
"""
import os
import json
import asyncio
import html
import base64
import logging
import streamlit as st
from typing import Dict, Any, Optional, List
from streamlit_app.config import THINKING_MESSAGE, MAX_FILES
from streamlit_app.utils.validators import validate_chat_message, validate_file
from streamlit_app.utils.api_client import APIClient
from streamlit_app.utils.session_state import (
    get_chat_history,
    add_chat_message,
    get_user_credentials,
    set_processing,
    is_processing,
    clear_chat_history,
    get_uploaded_files,
)

# Setup logger for debug logging
logger = logging.getLogger(__name__)

def _parse_json_if_string(value: Any) -> Any:
    """
    Attempt to parse a JSON string into Python objects.
    Returns the original value if parsing fails or if value is not a string.
    """
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _extract_analysis_payload(data: Any) -> Optional[Dict[str, Any]]:
    """
    Normalize the analysis payload returned by tools.
    Handles cases where the payload is wrapped in a 'full' field or provided as a JSON string.
    """
    parsed = _parse_json_if_string(data)

    if isinstance(parsed, dict):
        if "full" in parsed:
            full_payload = _parse_json_if_string(parsed.get("full"))
            if isinstance(full_payload, dict):
                return full_payload
        return parsed

    return None


def _normalize_analysis_result(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Flatten nested incremental_state into the top-level analysis_result so UI rendering
    can find step_number/planned_steps/current_version_summary even when the backend
    wraps them.

    Also aliases queue-format field names to Streamlit-expected names so both consumers
    can work from the same universal analysis_result structure.
    """
    if not isinstance(payload, dict):
        return {}

    incremental_state = payload.get("incremental_state") or {}
    if isinstance(incremental_state, dict):
        # Merge incremental_state first so any explicitly set top-level values win
        merged = {**incremental_state, **payload}
    else:
        merged = dict(payload)

    # Alias queue-format keys to Streamlit-expected keys (if not already present)
    if "sql_result_path" not in merged and "result_path" in merged:
        merged["sql_result_path"] = merged["result_path"]
    if "sql_result_summary" not in merged and "result_summary" in merged:
        merged["sql_result_summary"] = merged["result_summary"]

    if "queries_executed" not in merged:
        queries_executed = merged.get("result_tables")
        if isinstance(queries_executed, list):
            merged["queries_executed"] = queries_executed

    if "sql_outputs" not in merged:
        sql_outputs = merged.get("output_files")
        if isinstance(sql_outputs, list):
            merged["sql_outputs"] = sql_outputs

    # Extract sample_data from result_summary.sample_rows if not already present
    if "sample_data" not in merged:
        rs = merged.get("sql_result_summary") or merged.get("result_summary")
        if isinstance(rs, dict):
            sample_rows = rs.get("sample_rows")
            if isinstance(sample_rows, str):
                try:
                    merged["sample_data"] = json.loads(sample_rows)
                except (json.JSONDecodeError, TypeError):
                    pass
            elif isinstance(sample_rows, list):
                merged["sample_data"] = sample_rows

    return merged


def _load_csv_dataframe_from_path(result_path: Any, max_rows: int = 10000) -> Optional[Any]:
    """Load a CSV result file if the path exists locally."""
    if not isinstance(result_path, str) or not result_path:
        return None

    if not os.path.exists(result_path):
        return None

    try:
        import pandas as pd
        df = pd.read_csv(result_path, nrows=max_rows)
        if df.empty:
            return None
        return df
    except Exception:
        return None


def _load_sql_result_dataframe(analysis_result: Dict[str, Any], max_rows: int = 10000) -> Optional[Any]:
    """
    Load the SQL result file to display query results.

    Args:
        analysis_result: The analysis result dict containing sql_result_path
        max_rows: Maximum number of rows to load (default 10000)

    Returns:
        pandas.DataFrame or None
    """
    if not isinstance(analysis_result, dict):
        return None

    sql_result_path = analysis_result.get("sql_result_path")

    if not sql_result_path:
        return None

    return _load_csv_dataframe_from_path(sql_result_path, max_rows=max_rows)


def _collect_sql_result_entries(analysis_result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Normalize all final SQL outputs into a single list for rendering.

    Supports the legacy single-result fields plus multi-output fields emitted by
    the SQL agent (`queries_executed`, `result_tables`, `sql_outputs`).
    """
    if not isinstance(analysis_result, dict):
        return []

    collected: List[Dict[str, Any]] = []
    seen: set[str] = set()

    def add_entry(raw_entry: Any) -> None:
        if not isinstance(raw_entry, dict):
            return

        entry = dict(raw_entry)
        result_path = (
            entry.get("result_path")
            or entry.get("local_path")
            or entry.get("sql_result_path")
        )
        identity = (
            entry.get("query_id")
            or result_path
            or entry.get("filename")
            or entry.get("sql_query")
        )
        if not identity or identity in seen:
            return

        entry["result_path"] = result_path
        entry.setdefault("row_count", entry.get("total_rows"))
        entry.setdefault("column_count", entry.get("total_columns"))
        entry.setdefault("columns", entry.get("column_names"))
        seen.add(str(identity))
        collected.append(entry)

    queries_executed = analysis_result.get("queries_executed")
    if isinstance(queries_executed, list):
        for query in queries_executed:
            add_entry(query)

    sql_outputs = analysis_result.get("sql_outputs")
    if isinstance(sql_outputs, list):
        for output in sql_outputs:
            add_entry(output)

    if not collected:
        fallback_entry = {
            "query_id": analysis_result.get("query_id"),
            "sql_query": analysis_result.get("sql_query"),
            "result_path": analysis_result.get("sql_result_path"),
            "row_count": (analysis_result.get("sql_result_summary") or {}).get("row_count"),
            "column_count": (analysis_result.get("sql_result_summary") or {}).get("column_count"),
            "columns": (analysis_result.get("sql_result_summary") or {}).get("columns"),
            "sub_question": None,
        }
        add_entry(fallback_entry)

    return collected


def render_incremental_execution_state(analysis_result: Dict[str, Any], msg_index: int = 0) -> None:
    """
    Render incremental execution (Talk to Data) state including:
    - Mode badge
    - Step progress
    - Current version stats
    - Candidate preview with sample rows
    - User guidance

    Args:
        analysis_result: Analysis result dict containing incremental execution fields
        msg_index: Index of message in chat history (for unique button keys)
    """
    step_number = analysis_result.get("step_number", 0)
    awaiting_confirmation = analysis_result.get("awaiting_confirmation", False)
    can_revert = analysis_result.get("can_revert", False)
    pending_step_description = analysis_result.get("pending_step_description")
    planned_steps = analysis_result.get("planned_steps", []) or []
    completed_steps = analysis_result.get("completed_steps", []) or []
    current_version_summary = analysis_result.get("current_version_summary", {}) or {}
    candidate_version_summary = analysis_result.get("candidate_version_summary", {}) or {}

    # Display mode badge
    st.markdown("---")
    st.markdown("### 🔄 **Incremental Execution Mode**")

    # Display step progress
    if planned_steps:
        st.markdown(f"**📊 Progress: Step {step_number} of {len(planned_steps)}**")
        st.markdown("**Planned Steps:**")
        for i, step in enumerate(planned_steps, 1):
            # Check if this specific step is in completed_steps by matching step number
            step_prefix = f"Step {i}:"
            is_completed = any(comp_step.startswith(step_prefix) for comp_step in completed_steps)

            if is_completed:
                st.markdown(f"✅ {i}. {step}")
            elif step_number > 0 and i == step_number:
                st.markdown(f"⏳ {i}. {step} *(in progress)*")
            else:
                st.markdown(f"⏸️ {i}. {step}")

    # Display current version summary
    if current_version_summary:
        st.markdown("**📁 Current Versions:**")
        for file_id, summary in current_version_summary.items():
            if isinstance(summary, dict):
                table_name = summary.get("table_name", file_id)
                row_count = summary.get("row_count", 0)
                column_count = summary.get("column_count", 0)
                st.markdown(f"- **{table_name}**: {row_count:,} rows, {column_count} columns")

    # Display candidate version with sample rows (show even at step 0 when awaiting approval)
    if awaiting_confirmation and candidate_version_summary:
        st.markdown("---")
        st.markdown("**🔍 Candidate Version (Preview):**")

        for file_id, summary in candidate_version_summary.items():
            if isinstance(summary, dict):
                table_name = summary.get("table_name", file_id)
                row_count = summary.get("row_count", 0)
                column_count = summary.get("column_count", 0)
                sample_rows = summary.get("sample_rows", [])

                st.markdown(f"**{table_name}**: {row_count:,} rows, {column_count} columns")

                # Display sample rows if available
                if sample_rows and len(sample_rows) > 0:
                    import pandas as pd
                    df_sample = pd.DataFrame(sample_rows)
                    st.dataframe(df_sample, use_container_width=True)
                    st.caption(f"Showing {len(sample_rows)} sample rows from the candidate version")

    # Display instructional text
    if awaiting_confirmation:
        st.info(
            "⚠️ **Awaiting Your Confirmation**\n\n"
            "Please review the candidate version above and choose an action:"
        )

        # Add interactive confirmation buttons
        col1, col2, col3 = st.columns(3)

        # Generate unique key based on message index and file_id
        button_key_suffix = f"_msg{msg_index}"
        if candidate_version_summary:
            for file_id in candidate_version_summary.keys():
                button_key_suffix = f"_msg{msg_index}_{file_id}"
                break

        with col1:
            if st.button("✅ Accept & Proceed", key=f"accept{button_key_suffix}", use_container_width=True):
                st.session_state.pending_user_message = "yes, accept and proceed to the next step"
                st.rerun()

        with col2:
            if st.button("❌ Reject Changes", key=f"reject{button_key_suffix}", use_container_width=True):
                st.session_state.pending_user_message = "no, reject these changes. Let me provide corrections."
                st.rerun()

        with col3:
            if st.button("↩️ Revert to Previous", key=f"revert{button_key_suffix}",
                         disabled=not can_revert, use_container_width=True):
                if step_number > 1:
                    st.session_state.pending_user_message = f"revert to step {step_number - 1}"
                    st.rerun()

        st.caption("💡 Or type your response directly in the chat box below")
    elif pending_step_description:
        st.info(f"**Next Step:** {pending_step_description}")

    # Display revert capability
    if can_revert:
        st.caption(f"💡 You can revert to any previous step if needed (currently at step {step_number})")

    st.markdown("---")


def render_chat_interface() -> None:
    """
    Render the main chat interface
    """
    st.markdown(
        """
        <style>
        .chat-container {
            max-height: 600px;
            overflow-y: auto;
            padding: 10px;
            border-radius: 10px;
            background-color: #f8fafa;
        }
        .messages-wrapper {
            display: flex;
            flex-direction: column;
            gap: 8px;
        }
        .message-row {
            display: flex;
            align-items: flex-start;
            gap: 8px;
            margin-bottom: 32px;
        }
        .message-row-user {
            justify-content: flex-end;
        }
        .message-row-assistant {
            justify-content: flex-start;
        }
        .user-avatar {
            width: 32px;
            height: 32px;
            border-radius: 50%;
            background: #028080;
            color: white;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: bold;
            font-size: 14px;
            flex-shrink: 0;
        }
        .assistant-avatar {
            width: 32px;
            height: 32px;
            flex-shrink: 0;
        }
        .assistant-avatar img {
            width: 100%;
            height: 100%;
            object-fit: contain;
        }
        .user-message {
            background-color: #028080;
            color: white;
            padding: 10px 14px;
            border-radius: 18px;
            max-width: 80%;
            word-wrap: break-word;
            overflow-wrap: break-word;
            font-size: 0.95rem;
        }
        .assistant-message {
            background-color: #f0f7f7;
            color: #324650;
            padding: 10px 14px;
            border-radius: 18px;
            max-width: 80%;
            border: 1px solid #028080;
            word-wrap: break-word;
            overflow-wrap: break-word;
            font-size: 0.95rem;
        }
        .thinking-indicator {
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 16px;
        }
        .thinking-pulse {
            width: 24px;
            height: 24px;
            border-radius: 50%;
            background: #028080;
            animation: pulse 1.5s ease-in-out infinite;
        }
        @keyframes pulse {
            0%, 100% {
                opacity: 0.4;
                transform: scale(0.95);
            }
            50% {
                opacity: 1;
                transform: scale(1);
            }
        }
        .thinking-text {
            color: #324650;
            font-size: 14px;
        }
        .welcome-container {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 40px 20px;
            text-align: center;
        }
        .welcome-title {
            font-size: 24px;
            font-weight: 600;
            color: #324650;
            margin: 15px 0 8px 0;
        }
        .welcome-subtitle {
            font-size: 14px;
            color: #5c6c75;
            margin-bottom: 20px;
        }
        .suggestion-buttons {
            display: flex;
            gap: 12px;
            flex-wrap: wrap;
            justify-content: center;
        }
        
        /* Hide Streamlit's file uploader in the main content area only */
        /* This ensures the sidebar uploader remains visible */
        section[data-testid="stMain"] [data-testid="stFileUploader"] {
            height: 0;
            width: 0;
            opacity: 0;
            overflow: hidden;
            position: absolute !important;
            z-index: -1;
            padding: 0 !important;
            margin: 0 !important;
        }
        
        /* Also hide the label associated with it if possible, though strict structure might vary */
        section[data-testid="stMain"] [data-testid="stFileUploader"] label {
            display: none;
        }
        
        /* Download button styling - match success notification colors */
        div[data-testid="stDownloadButton"] > button,
        button[data-testid*="download_recon_summary"] {
            background-color: #e8f2f2 !important;
            border: 1px solid #70a7a7 !important;
            color: #324650 !important;
            border-radius: 6px !important;
            font-weight: 500 !important;
        }
        div[data-testid="stDownloadButton"] > button:hover,
        button[data-testid*="download_recon_summary"]:hover {
            background-color: #d0e8e8 !important;
            border-color: #5a8f8f !important;
        }
        button[kind="secondary"][data-testid*="download_recon_summary"] {
            background-color: #e8f2f2 !important;
            border: 1px solid #70a7a7 !important;
            color: #324650 !important;
        }
        button[kind="secondary"][data-testid*="download_recon_summary"]:hover {
            background-color: #d0e8e8 !important;
            border-color: #5a8f8f !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Chat messages container
    chat_container = st.container()

    with chat_container:
        render_chat_messages()

    # Chat input at the bottom
    render_chat_input()


def _get_zen_symbol_base64() -> str:
    """Get base64 encoded Zen symbol for avatar"""
    symbol_path = os.path.join(os.path.dirname(__file__), "..", "assets", "zen-symbol.png")
    if os.path.exists(symbol_path):
        with open(symbol_path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    return ""


def _get_user_initials() -> str:
    """Get user initials from credentials"""
    credentials = get_user_credentials()
    user_id = credentials.get("user_id", "U")
    if user_id:
        # Take first letter of user_id
        return user_id[0].upper()
    return "U"


def render_chat_messages() -> None:
    """
    Render all chat messages from history
    """
    chat_history = get_chat_history()

    if len(chat_history) == 0:
        # Claude-style centered welcome screen
        zen_symbol_b64 = _get_zen_symbol_base64()
        symbol_html = ""
        if zen_symbol_b64:
            symbol_html = f'<img src="data:image/png;base64,{zen_symbol_b64}" style="width: 80px; height: 80px;">'

        st.markdown(
            f'''
            <div class="welcome-container">
                {symbol_html}
                <div class="welcome-title">Chat with Zen AI</div>
                <div class="welcome-subtitle">Ask me anything about your data</div>
            </div>
            ''',
            unsafe_allow_html=True
        )


        return

    # Get assets for avatars
    zen_symbol_b64 = _get_zen_symbol_base64()
    user_initials = _get_user_initials()

    # Display messages
    for msg_index, message in enumerate(chat_history):
        role = message.get("role", "user")
        content = message.get("content", "")
        metadata = message.get("metadata", {})

        if role == "user":
            # User messages on the right side with avatar
            col1, col2 = st.columns([3, 7])
            with col2:
                escaped_content = html.escape(content)
                st.markdown(
                    f'''
                    <div class="message-row message-row-user">
                        <div class="user-message">{escaped_content}</div>
                        <div class="user-avatar">{user_initials}</div>
                    </div>
                    ''',
                    unsafe_allow_html=True
            )
        else:
            # Assistant messages on the left side with avatar
            col_avatar, col_content = st.columns([1, 12])

            with col_avatar:
                if zen_symbol_b64:
                    st.markdown(
                        f'<div class="assistant-avatar"><img src="data:image/png;base64,{zen_symbol_b64}"></div>',
                        unsafe_allow_html=True,
                    )

            with col_content:
                # If we have structured metadata, render it directly (no empty bubble)
                if metadata and isinstance(metadata, dict):
                    render_structured_response(content, metadata, msg_index=msg_index)
                else:
                    escaped_content = html.escape(content)
                    st.markdown(
                        f'<div class="assistant-message">{escaped_content}</div>',
                        unsafe_allow_html=True,
                    )
            
            # Add spacing between assistant messages
            st.markdown('<div style="height: 32px;"></div>', unsafe_allow_html=True)


def render_structured_response(content: str, metadata: Dict[str, Any], msg_index: int = 0) -> None:
    """
    Render structured agent response with metadata

    Args:
        content: Message content
        metadata: Additional response metadata
        msg_index: Index of message in chat history (for unique button keys)
    """
    # Display main content unless it duplicates the summary
    task_summary = metadata.get("task_summary", "")
    content_display = content.strip()
    if task_summary and content_display and task_summary.strip() == content_display:
        content_display = ""

    if content_display:
        st.markdown(content)

    # Display task breakdown if available
    task_breakdown = metadata.get("task_breakdown", [])
    if task_breakdown and len(task_breakdown) > 0:
        st.markdown("**📋 Task Breakdown:**")
        for i, task in enumerate(task_breakdown, 1):
            st.markdown(f"{i}. {task}")

    # Display task summary if available
    if task_summary:
        st.markdown(f"**📝 Summary:** {task_summary}")

    # Check for Data Analyst response with analysis_result (nested structure)
    analysis_result_raw = metadata.get("analysis_result")
    analysis_result = _extract_analysis_payload(analysis_result_raw)
    if analysis_result:
        analysis_result = _normalize_analysis_result(analysis_result)

    if analysis_result and isinstance(analysis_result, dict):
        # Display incremental execution state if in incremental mode
        execution_mode = analysis_result.get("execution_mode", "standard")
        step_number = analysis_result.get("step_number", 0)
        planned_steps = analysis_result.get("planned_steps", [])

        if execution_mode == "incremental":
            # Keep the banner visible across all incremental steps
            if planned_steps:
                st.info(
                    "🔄 **Incremental Execution Mode Active**\n\n"
                    "I will execute this analysis step-by-step. You will review and approve "
                    "each step before proceeding to the next."
                )

            render_incremental_execution_state(analysis_result, msg_index=msg_index)

        # Display insights from Data Analyst
        insights = analysis_result.get("insights", [])
        if insights and len(insights) > 0:
            st.markdown("**💡 Key Insights:**")
            for insight in insights:
                st.markdown(f"- {insight}")

        sql_result_summary = analysis_result.get("sql_result_summary") or {}
        sql_result_entries = _collect_sql_result_entries(analysis_result)

        if sql_result_entries:
            if len(sql_result_entries) == 1:
                st.markdown("**📄 Query Result:**")
            else:
                st.markdown(f"**📄 Query Results ({len(sql_result_entries)}):**")

            for idx, entry in enumerate(sql_result_entries, start=1):
                entry_sql_query = entry.get("sql_query")
                entry_result_path = entry.get("result_path")
                entry_row_count = entry.get("row_count")
                entry_column_count = entry.get("column_count")
                entry_sub_question = entry.get("sub_question")
                entry_filename = entry.get("filename")

                title_parts = [f"Result {idx}"]
                if entry_sub_question:
                    title_parts.append(str(entry_sub_question))
                elif entry_filename:
                    title_parts.append(str(entry_filename))

                with st.expander(" - ".join(title_parts), expanded=len(sql_result_entries) == 1):
                    if entry_sql_query:
                        st.code(entry_sql_query, language="sql")

                    if entry_row_count is not None or entry_column_count is not None:
                        st.write(
                            f"**Results:** {entry_row_count if entry_row_count is not None else 'N/A'} rows, "
                            f"{entry_column_count if entry_column_count is not None else 'N/A'} columns"
                        )

                    query_results_df = _load_csv_dataframe_from_path(entry_result_path)
                    total_row_count = entry_row_count
                    try:
                        total_row_count = int(total_row_count)
                    except (TypeError, ValueError):
                        total_row_count = 0

                    if query_results_df is not None:
                        st.dataframe(query_results_df, use_container_width=True)
                        if total_row_count > len(query_results_df):
                            st.caption(
                                f"Showing first {len(query_results_df)} of {total_row_count} total rows"
                            )
                        else:
                            st.caption(f"Showing all {len(query_results_df)} rows returned by this query")
                    elif idx == 1:
                        # Only fall back to primary sample data once when the local file is unavailable.
                        sample_data_raw = analysis_result.get("sample_data")
                        sample_data = _parse_json_if_string(sample_data_raw)
                        if (not sample_data or not isinstance(sample_data, list)) and sql_result_summary:
                            sample_rows_raw = sql_result_summary.get("sample_rows")
                            sample_data = _parse_json_if_string(sample_rows_raw)

                        awaiting_confirmation = analysis_result.get("awaiting_confirmation", False)
                        candidate_version_summary = analysis_result.get("candidate_version_summary", {})
                        show_sample = not (
                            execution_mode == "incremental"
                            and awaiting_confirmation
                            and candidate_version_summary
                        )

                        if sample_data and isinstance(sample_data, list) and len(sample_data) > 0 and show_sample:
                            st.markdown("**📋 Sample Data:**")
                            import pandas as pd
                            df = pd.DataFrame(sample_data[:10])
                            st.dataframe(df, use_container_width=True)
                            if total_row_count > 0:
                                st.caption(
                                    f"Showing {len(df)} sample rows from {total_row_count} total results"
                                )
                            else:
                                st.caption(f"Showing {len(df)} sample rows from the results")
        else:
            sample_data_raw = analysis_result.get("sample_data")
            sample_data = _parse_json_if_string(sample_data_raw)
            if (not sample_data or not isinstance(sample_data, list)) and sql_result_summary:
                sample_rows_raw = sql_result_summary.get("sample_rows")
                sample_data = _parse_json_if_string(sample_rows_raw)

            awaiting_confirmation = analysis_result.get("awaiting_confirmation", False)
            candidate_version_summary = analysis_result.get("candidate_version_summary", {})
            show_sample = not (
                execution_mode == "incremental"
                and awaiting_confirmation
                and candidate_version_summary
            )

            if sample_data and isinstance(sample_data, list) and len(sample_data) > 0 and show_sample:
                st.markdown("**📋 Sample Data:**")
                import pandas as pd
                df = pd.DataFrame(sample_data[:10])
                st.dataframe(df, use_container_width=True)
                total_row_count = sql_result_summary.get("row_count", 0) if sql_result_summary else 0
                try:
                    total_row_count = int(total_row_count)
                except (TypeError, ValueError):
                    total_row_count = 0
                if total_row_count > 0:
                    st.caption(f"Showing {len(df)} sample rows from {total_row_count} total results")
                else:
                    st.caption(f"Showing {len(df)} sample rows from the results")

        # Display visualizations from Data Analyst if present
        visualization_rendered = False
        visualizations_obj = _parse_json_if_string(analysis_result.get("visualizations"))
        
        if isinstance(visualizations_obj, list) and len(visualizations_obj) > 0:
            from streamlit_app.components.visualization import render_grid_visualizations
            st.markdown("---")
            render_grid_visualizations(visualizations_obj)
            st.markdown("---")
            visualization_rendered = True

        # Display recommended next steps from Data Analyst
        recommended_next_steps = analysis_result.get("recommended_next_steps", [])
        if recommended_next_steps and len(recommended_next_steps) > 0:
            st.markdown("**🎯 Recommended Next Steps:**")
            for i, step in enumerate(recommended_next_steps, 1):
                st.markdown(f"{i}. {step}")

    # Check for direct visualizations field (simplified structure)
    if not locals().get('visualization_rendered', False):
        meta_visualizations = _parse_json_if_string(metadata.get("visualizations"))
        
        if isinstance(meta_visualizations, list) and len(meta_visualizations) > 0:
            from streamlit_app.components.visualization import render_grid_visualizations
            st.markdown("---")
            render_grid_visualizations(meta_visualizations)
            st.markdown("---")
            visualization_rendered = True

    # Display status
    # In incremental mode, prefer analysis_result status over metadata status
    # to avoid showing misleading error badges from UserBuddy wrapper
    status = metadata.get("status")
    if analysis_result and isinstance(analysis_result, dict):
        execution_mode = analysis_result.get("execution_mode", "standard")
        if execution_mode == "incremental":
            # Use Data Analyst's status instead of UserBuddy's wrapper status
            status = analysis_result.get("status", status)

    if status:
        if status == "completed":
            st.success(f"✅ Status: {status}")
        elif status == "failed" or status == "error":
            st.error(f"❌ Status: {status}")
        else:
            st.info(f"ℹ️ Status: {status}")

    # Display questions to user at the end for better readability
    questions = metadata.get("questions_to_user", [])
    if questions and len(questions) > 0:
        st.markdown("**❓ Questions:**")
        for question in questions:
            st.warning(question)

    # Reconciliation artifacts from API (S3 keys / filenames; matches production ATTACHMENT metadata)
    output_files_meta = metadata.get("output_files")
    if output_files_meta and isinstance(output_files_meta, list) and len(output_files_meta) > 0:
        with st.expander("📎 Reconciliation artifacts", expanded=False):
            for f in output_files_meta:
                if not isinstance(f, dict):
                    continue
                fn = f.get("filename") or "(unknown file)"
                st.markdown(f"**{fn}**")
                s3_key = f.get("s3_key")
                if s3_key:
                    st.caption(f"S3 key: `{s3_key}`")
                ct = f.get("content_type")
                if ct:
                    st.caption(f"Type: {ct}")

    # Display reconciliation report if completed
    # DEBUG: Log all metadata to trace recon_completed flag
    logger.info(f"[DEBUG RECON REPORT] msg_index={msg_index}, metadata keys: {list(metadata.keys()) if metadata else 'None'}")
    logger.info(f"[DEBUG RECON REPORT] recon_completed={metadata.get('recon_completed')}, full metadata: {metadata}")
    
    if metadata.get("recon_completed"):
        logger.info(f"[DEBUG RECON REPORT] recon_completed=True, proceeding to fetch report")
        user_credentials = get_user_credentials()
        project_id = user_credentials.get("project_id")
        user_id = user_credentials.get("user_id")
        
        logger.info(f"[DEBUG RECON REPORT] user_id={user_id}, project_id={project_id}")
        logger.info(f"[DEBUG RECON REPORT] full credentials keys: {list(user_credentials.keys())}")
        
        if project_id:
            report_data_key = f"recon_report_data_{msg_index}"
            
            # Fetch report if not already in session state
            if report_data_key not in st.session_state:
                try:
                    api_client = APIClient()
                    logger.info(f"[DEBUG RECON REPORT] Calling API: download_recon_report_by_project(project_id={project_id})")
                    # Use a synchronous way to run the async method or just run it once
                    # Since this is during render, we should be careful with blocking calls
                    # but the existing pattern uses asyncio.run for downloads
                    fetched_data, error = asyncio.run(
                        api_client.download_recon_report_by_project(project_id, user_credentials)
                    )
                    logger.info(f"[DEBUG RECON REPORT] API Response - fetched_data length: {len(fetched_data) if fetched_data else 0}, error: {error}")
                    if fetched_data and not error:
                        decoded_content = fetched_data.decode("utf-8")
                        st.session_state[report_data_key] = decoded_content
                        logger.info(f"[DEBUG RECON REPORT] Successfully stored report in session state, content length: {len(decoded_content)}")
                    else:
                        st.session_state[report_data_key] = None # Mark as tried but failed
                        logger.warning(f"[DEBUG RECON REPORT] No data or error occurred, error: {error}")
                except Exception as e:
                    logger.error(f"[DEBUG RECON REPORT] Exception fetching recon report: {e}", exc_info=True)
                    st.session_state[report_data_key] = None
            else:
                logger.info(f"[DEBUG RECON REPORT] Report already in session state: {report_data_key}")
            
            # Display report if available
            report_md = st.session_state.get(report_data_key)
            logger.info(f"[DEBUG RECON REPORT] Report content available: {report_md is not None}, length: {len(report_md) if report_md else 0}")
            if report_md:
                st.markdown("---")
                st.markdown("### 📋 Reconciliation Report")
                st.markdown(report_md)
                st.markdown("---")
            else:
                logger.warning(f"[DEBUG RECON REPORT] No report content to display")
        else:
            logger.warning(f"[DEBUG RECON REPORT] No project_id available in credentials")

    # Display download buttons for reconciliation summary and result when recon is completed
    if metadata.get("recon_completed"):
        user_credentials = get_user_credentials()
        project_id = user_credentials.get("project_id")
        
        if project_id:
            # Create unique keys for this message - summary
            download_data_key = f"recon_download_data_{msg_index}"
            download_filename_key = f"recon_download_filename_{msg_index}"
            download_button_key = f"download_recon_summary_{msg_index}"
            download_trigger_key = f"recon_download_trigger_{msg_index}"
            
            # Create unique keys for this message - result
            result_download_data_key = f"recon_result_download_data_{msg_index}"
            result_download_filename_key = f"recon_result_download_filename_{msg_index}"
            result_download_button_key = f"download_recon_result_{msg_index}"
            result_download_trigger_key = f"recon_result_download_trigger_{msg_index}"
            
            # Check for triggers and fetch data BEFORE rendering buttons
            # This ensures download_button is shown immediately after first click
            
            # Handle summary download trigger - fetch data when trigger is set
            if st.session_state.get(download_trigger_key, False):
                # Clear trigger flag
                st.session_state[download_trigger_key] = False
                
                # Fetch data immediately and store in session state
                try:
                    api_client = APIClient()
                    fetched_data, error = asyncio.run(
                        api_client.download_recon_summary_by_project(project_id, user_credentials)
                    )
                    
                    if error:
                        st.session_state[f"{download_data_key}_error"] = error
                    elif fetched_data:
                        # Generate filename
                        generated_filename = f"reconciliation_summary_{project_id}_{user_credentials.get('user_id', 'user')}.csv"
                        
                        # Store in session state
                        st.session_state[download_data_key] = fetched_data
                        st.session_state[download_filename_key] = generated_filename
                        # Set flag to indicate we just fetched (for auto-trigger)
                        st.session_state[f"{download_data_key}_just_fetched"] = True
                except Exception as e:
                    st.session_state[f"{download_data_key}_error"] = str(e)
            
            # Handle result download trigger - fetch data when trigger is set
            if st.session_state.get(result_download_trigger_key, False):
                # Clear trigger flag
                st.session_state[result_download_trigger_key] = False
                
                # Fetch data immediately and store in session state
                try:
                    api_client = APIClient()
                    fetched_data, error = asyncio.run(
                        api_client.download_recon_result_by_project(project_id, user_credentials)
                    )
                    
                    if error:
                        st.session_state[f"{result_download_data_key}_error"] = error
                    elif fetched_data:
                        # Generate filename
                        generated_filename = f"reconciliation_result_{project_id}_{user_credentials.get('user_id', 'user')}.csv"
                        
                        # Store in session state
                        st.session_state[result_download_data_key] = fetched_data
                        st.session_state[result_download_filename_key] = generated_filename
                        # Set flag to indicate we just fetched (for auto-trigger)
                        st.session_state[f"{result_download_data_key}_just_fetched"] = True
                except Exception as e:
                    st.session_state[f"{result_download_data_key}_error"] = str(e)
            
            # Create columns for side-by-side buttons with equal spacing
            col1, spacer, col2 = st.columns([1, 0.1, 1])
            
            # Column 1: Reconciliation Summary Button
            with col1:
                # Check for errors first
                error_msg = st.session_state.get(f"{download_data_key}_error")
                if error_msg:
                    st.error(f"❌ Error downloading file: {error_msg}")
                    # Clear error after displaying
                    del st.session_state[f"{download_data_key}_error"]
                
                # Check if we have the summary file data (from trigger fetch or cache)
                file_data = st.session_state.get(download_data_key)
                filename = st.session_state.get(download_filename_key)
                
                # Track if we just fetched data (to auto-trigger download)
                just_fetched_key = f"{download_data_key}_just_fetched"
                just_fetched = st.session_state.get(just_fetched_key, False)
                
                if file_data and filename:
                    # Show download button with data
                    download_clicked = st.download_button(
                        label="📥 Download Reconciliation Summary",
                        data=file_data,
                        file_name=filename,
                        mime="text/csv",
                        key=download_button_key,
                        use_container_width=True
                    )
                    
                    # Auto-trigger download if we just fetched the data
                    if just_fetched and not download_clicked:
                        # Clear the flag first
                        st.session_state[just_fetched_key] = False
                        # Use JavaScript to trigger the download button click with retry
                        import streamlit.components.v1 as components
                        auto_download_js = '''
                        <script>
                        (function() {
                            function triggerDownload() {
                                // Search for button by text content (more reliable)
                                const buttons = window.parent.document.querySelectorAll('button');
                                for (const button of buttons) {
                                    if (button.textContent && button.textContent.includes('Download Reconciliation Summary') && 
                                        !button.disabled && button.offsetParent !== null) {
                                        button.click();
                                        return true;
                                    }
                                }
                                return false;
                            }
                            
                            // Try multiple times with delays to account for rendering
                            setTimeout(triggerDownload, 50);
                            setTimeout(triggerDownload, 150);
                            setTimeout(triggerDownload, 300);
                        })();
                        </script>
                        '''
                        components.html(auto_download_js, height=0)
                else:
                    # Show button that sets trigger flag - will fetch data and rerun to show download button
                    if st.button("📥 Download Reconciliation Summary", key=download_button_key, use_container_width=True):
                        st.session_state[download_trigger_key] = True
                        st.rerun()
            
            # Column 2: Reconciliation Result Button
            with col2:
                # Check for errors first
                result_error_msg = st.session_state.get(f"{result_download_data_key}_error")
                if result_error_msg:
                    st.error(f"❌ Error downloading file: {result_error_msg}")
                    # Clear error after displaying
                    del st.session_state[f"{result_download_data_key}_error"]
                
                # Check if we have the result file data (from trigger fetch or cache)
                result_file_data = st.session_state.get(result_download_data_key)
                result_filename = st.session_state.get(result_download_filename_key)
                
                # Track if we just fetched data (to auto-trigger download)
                result_just_fetched_key = f"{result_download_data_key}_just_fetched"
                result_just_fetched = st.session_state.get(result_just_fetched_key, False)
                
                if result_file_data and result_filename:
                    # Show download button with data
                    result_download_clicked = st.download_button(
                        label="📥 Download Reconciliation Result",
                        data=result_file_data,
                        file_name=result_filename,
                        mime="text/csv",
                        key=result_download_button_key,
                        use_container_width=True
                    )
                    
                    # Auto-trigger download if we just fetched the data
                    if result_just_fetched and not result_download_clicked:
                        # Clear the flag first
                        st.session_state[result_just_fetched_key] = False
                        # Use JavaScript to trigger the download button click with retry
                        import streamlit.components.v1 as components
                        auto_download_js = '''
                        <script>
                        (function() {
                            function triggerDownload() {
                                // Search for button by text content (more reliable)
                                const buttons = window.parent.document.querySelectorAll('button');
                                for (const button of buttons) {
                                    if (button.textContent && button.textContent.includes('Download Reconciliation Result') && 
                                        !button.disabled && button.offsetParent !== null) {
                                        button.click();
                                        return true;
                                    }
                                }
                                return false;
                            }
                            
                            // Try multiple times with delays to account for rendering
                            setTimeout(triggerDownload, 50);
                            setTimeout(triggerDownload, 150);
                            setTimeout(triggerDownload, 300);
                        })();
                        </script>
                        '''
                        components.html(auto_download_js, height=0)
                else:
                    # Show button that sets trigger flag - will fetch data and rerun to show download button
                    if st.button("📥 Download Reconciliation Result", key=result_download_button_key, use_container_width=True):
                        st.session_state[result_download_trigger_key] = True
                        st.rerun()


def render_chat_input() -> None:
    """
    Render the chat input field and send button with file upload
    """
    # Clear chat input if flagged (must happen BEFORE widget is rendered)
    if st.session_state.get("clear_chat_input", False):
        st.session_state.clear_chat_input = False
        st.session_state["chat_text_input"] = ""

    # Check for pending message to send (either from confirmation buttons or form submission)
    if "pending_user_message" in st.session_state:
        pending_msg = st.session_state.pending_user_message
        del st.session_state.pending_user_message

        # Process the message
        set_processing(True)
        
        # Show processing indicator immediately before blocking call
        st.markdown(
            '''
            <div class="thinking-indicator">
                <div class="thinking-pulse"></div>
                <span class="thinking-text">Thinking...</span>
            </div>
            ''',
            unsafe_allow_html=True
        )
        
        asyncio.run(send_message_to_agent(pending_msg))
        set_processing(False)
        st.rerun()
        return  # Skip rendering input form

    # Check if processing
    processing = is_processing()

    # Check remaining file upload slots
    uploaded_files = get_uploaded_files()
    remaining_slots = MAX_FILES - len(uploaded_files)

    # Layout: Plus button | Text input | Send button
    # Use standard top alignment, then use CSS to position button at bottom
    plus_col, input_col, btn_col = st.columns([0.05, 0.80, 0.15])

    with plus_col:
        # Plus button for file upload (Claude style) - Hybrid approach
        if remaining_slots > 0:
            import streamlit.components.v1 as components

            # 1. Render custom "+" button using st.components.v1.html
            # This renders in an iframe, completely isolated from Streamlit styling
            button_html = '''
            <style>
                .plus-btn-wrapper {
                    display: inline-block;
                }
                .plus-btn {
                    width: 32px;
                    height: 32px;
                    border-radius: 50%;
                    background: #f0f2f6;
                    border: 1px solid #e0e0e0;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    font-size: 20px;
                    font-weight: 300;
                    color: #555;
                    cursor: pointer;
                    transition: all 0.2s;
                }
                .plus-btn:hover {
                    background: #e0e2e6;
                    border-color: #028080;
                    color: #028080;
                }
            </style>
            <div class="plus-btn-wrapper">
                <button class="plus-btn" onclick="
                    const uploaders = window.parent.document.querySelectorAll('input[type=file]');
                    if (uploaders.length > 0) {
                        uploaders[uploaders.length - 1].click();
                    }
                ">+</button>
            </div>
            '''
            components.html(button_html, height=50)

            # 2. Hidden file uploader - Streamlit handles the actual upload
            # Uses sr-only pattern to completely hide from visual layout
            uploaded_file_list = st.file_uploader(
                "Upload",
                type=["csv"],
                accept_multiple_files=True,
                key="chat_file_uploader",
                label_visibility="collapsed",
            )
        else:
            # Disabled plus button when max files reached
            disabled_html = f'''
            <div style="
                width: 44px;
                height: 44px;
                border-radius: 50%;
                background: #f0f2f6;
                border: 1px solid #e0e0e0;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 28px;
                font-weight: 300;
                color: #ccc;
                cursor: not-allowed;
            " title="Maximum {MAX_FILES} files reached">+</div>
            '''
            st.markdown(disabled_html, unsafe_allow_html=True)
            uploaded_file_list = None

    # Handle file upload (process outside the narrow column to avoid spinner issues)
    if uploaded_file_list:
        files_selected = list(uploaded_file_list)
        existing_files = {f.get("filename") for f in uploaded_files}
        uploaded_count = 0

        if len(files_selected) > remaining_slots:
            st.warning(
                f"You can only upload {remaining_slots} more file(s). "
                "Extra files will be ignored."
            )

        from streamlit_app.components.file_upload import upload_file

        for uploaded_file in files_selected:
            if uploaded_count >= remaining_slots:
                break

            if uploaded_file.name in existing_files:
                continue

            file_size = uploaded_file.size
            is_valid, error_msg = validate_file(uploaded_file.name, file_size)

            if not is_valid:
                st.error(error_msg)
                continue

            with st.spinner(f"Uploading {uploaded_file.name}..."):
                success = asyncio.run(upload_file(uploaded_file))
                if success:
                    uploaded_count += 1
                    existing_files.add(uploaded_file.name)
                    if uploaded_count >= remaining_slots:
                        break

        if uploaded_count > 0:
            st.rerun()

    with input_col:
        # Chat input using text_area for Cmd+Enter support
        user_message = st.text_area(
            "Message",
            placeholder="Ask me anything about your data...",
            disabled=processing,
            label_visibility="collapsed",
            key="chat_text_input",
            height=68 # Small enough for 1-2 lines, grows slightly if needed or scrolls
        )

        # JavaScript for Cmd+Enter (Mac) / Ctrl+Enter (Win/Linux) to submit
        import streamlit.components.v1 as components
        keyboard_js = '''
        <script>
        const chatInput = window.parent.document.querySelector('textarea[aria-label="Message"]');
        if (chatInput) {
            chatInput.addEventListener('keydown', function(e) {
                if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
                    // Find the Send button and click it
                    const buttons = window.parent.document.querySelectorAll('button');
                    for (let btn of buttons) {
                        if (btn.innerText.includes('Send')) {
                            btn.click();
                            break;
                        }
                    }
                }
            });
        }
        </script>
        '''
        components.html(keyboard_js, height=0)

    with btn_col:
        send_clicked = st.button("Send", disabled=processing, use_container_width=True)

    # JavaScript to align Send button bottom with textarea bottom
    import streamlit.components.v1 as components
    align_js = '''
    <script>
    (function() {
        function alignButton() {
            const doc = window.parent.document;
            const textarea = doc.querySelector('textarea[aria-label="Message"]');
            const sendBtn = Array.from(doc.querySelectorAll('button')).find(b => b.innerText.trim() === 'Send');

            if (!textarea || !sendBtn) return false;

            // Get the bounding rectangles
            const textareaRect = textarea.getBoundingClientRect();
            const btnRect = sendBtn.getBoundingClientRect();

            // Calculate how much to move the button down
            // We want: btnRect.bottom = textareaRect.bottom
            // So offset = textareaRect.bottom - btnRect.bottom
            const offset = textareaRect.bottom - btnRect.bottom;

            if (Math.abs(offset) > 1) {
                // Apply transform to move button down
                sendBtn.style.transform = `translateY(${offset}px)`;
            }
            return true;
        }

        // Run multiple times to catch Streamlit re-renders
        setTimeout(alignButton, 100);
        setTimeout(alignButton, 300);
        setTimeout(alignButton, 500);
        setTimeout(alignButton, 1000);

        // Also observe for changes
        const observer = new MutationObserver(() => {
            setTimeout(alignButton, 50);
        });
        setTimeout(() => {
            const main = window.parent.document.querySelector('[data-testid="stMain"]');
            if (main) observer.observe(main, { childList: true, subtree: true });
        }, 200);
    })();
    </script>
    '''
    components.html(align_js, height=0)

    # Handle button actions
    if send_clicked and user_message:
        is_valid, error_msg = validate_chat_message(user_message)
        if not is_valid:
            st.error(error_msg)
        else:
            add_chat_message("user", user_message)
            st.session_state.pending_user_message = user_message
            # Flag to clear the text input on next render
            st.session_state.clear_chat_input = True
            st.rerun()

    # Show processing indicator with pulsing animation (if we are rendering normally and processing is true)
    if processing:
        st.markdown(
            '''
            <div class="thinking-indicator">
                <div class="thinking-pulse"></div>
                <span class="thinking-text">Thinking...</span>
            </div>
            ''',
            unsafe_allow_html=True
        )


async def send_message_to_agent(user_message: str) -> None:
    """
    Send message to the User Buddy agent and process response

    Args:
        user_message: User's message
    """
    try:
        api_client = APIClient()
        user_context = get_user_credentials()

        # Send message to agent (custom pulsing indicator shown via render_chat_input)
        response, error = await api_client.send_chat_message(
            user_msg=user_message, user_context=user_context
        )

        if error or not response:
            error_message = f"❌ Error: {error or 'No response from agent'}"
            add_chat_message("assistant", error_message)
            return

        # Extract response data
        if response.get("is_error", False):
            error_message = f"❌ Error: {response.get('message', 'Unknown error')}"
            add_chat_message("assistant", error_message)
            return

        # Parse agent response
        data = response.get("data", {})
        result = data.get("result", {})

        # Build response message
        status = result.get("status", "unknown")
        message_to_user = result.get("message_to_user", "")
        task_summary = result.get("task_summary", "")
        task_breakdown = result.get("task_breakdown", [])
        questions = result.get("questions_to_user", [])

        # Check if this is a Data Analyst response with analysis_result
        analysis_result_raw = result.get("analysis_result")
        analysis_result_candidate = _parse_json_if_string(analysis_result_raw)
        analysis_result = _extract_analysis_payload(analysis_result_candidate)
        if analysis_result is None and isinstance(analysis_result_candidate, dict):
            # Fall back to the original dict if we could not extract payload
            analysis_result = analysis_result_candidate
        if analysis_result:
            analysis_result = _normalize_analysis_result(analysis_result)

        # Determine response content priority
        if analysis_result and isinstance(analysis_result, dict):
            # For Data Analyst responses, prefer message_to_user (detailed LLM response)
            # over analysis_result.message (generic "SQL generation completed successfully")
            response_content = message_to_user or analysis_result.get("summary", "") or analysis_result.get("message", "") or task_summary or "Analysis completed"
        else:
            # For other agents, use standard fields
            response_content = message_to_user or task_summary or "Task processed"

        # Create metadata
        metadata = {
            "status": status,
            "task_breakdown": task_breakdown,
            "task_summary": task_summary,
            "questions_to_user": questions,
            "message_to_user": message_to_user,
        }

        # Check for recon_completed flag from user buddy response
        recon_completed = result.get("recon_completed", False)
        if recon_completed:
            metadata["recon_completed"] = True

        output_files = result.get("output_files")
        if output_files and isinstance(output_files, list):
            metadata["output_files"] = output_files

        # Add Data Analyst analysis_result to metadata if available
        if analysis_result and isinstance(analysis_result, dict):
            metadata["analysis_result"] = analysis_result

        # Also check for direct visualizations fields (for other agent types)
        visualizations_candidate = _parse_json_if_string(result.get("visualizations"))
        visualization_candidate = _parse_json_if_string(result.get("visualization"))
        
        if isinstance(visualizations_candidate, list):
            metadata["visualizations"] = visualizations_candidate
        if isinstance(visualization_candidate, dict):
            metadata["visualization"] = visualization_candidate

        # Add assistant message to chat
        add_chat_message("assistant", response_content, metadata=metadata)

    except Exception as e:
        error_message = f"❌ Error processing message: {str(e)}"
        add_chat_message("assistant", error_message)
