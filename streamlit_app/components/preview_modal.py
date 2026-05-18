"""
File preview modal component for displaying data preview and download functionality
"""
import streamlit as st
import pandas as pd
import asyncio
from typing import Optional
from streamlit_app.utils.api_client import APIClient
from streamlit_app.utils.session_state import get_user_credentials


@st.dialog("Data Preview", width="large")
def render_preview_modal() -> None:
    """
    Render the preview modal dialog with data preview and download button.

    Uses session state:
    - preview_file_id: The file ID to preview
    - preview_filename: The original filename for download
    """
    file_id = st.session_state.get("preview_file_id")
    filename = st.session_state.get("preview_filename", "file.csv")

    if not file_id:
        st.error("No file selected for preview")
        if st.button("Close"):
            st.session_state.pop("preview_file_id", None)
            st.session_state.pop("preview_filename", None)
        return

    # Fetch preview data via API
    api_client = APIClient()
    user_context = get_user_credentials()

    # Fetch both preview data and full file data for download
    with st.spinner("Loading preview..."):
        preview_data, preview_error = asyncio.run(
            api_client.get_file_preview(file_id, user_context, max_rows=50)
        )
        # Also fetch full file for download button
        file_bytes, download_error = asyncio.run(
            api_client.download_file(file_id, user_context)
        )

    if preview_error:
        st.error(f"Failed to load preview: {preview_error}")
        if st.button("Close", key="close_error"):
            st.session_state.pop("preview_file_id", None)
            st.session_state.pop("preview_filename", None)
        return

    if not preview_data:
        st.warning("No data available for preview")
        if st.button("Close", key="close_no_data"):
            st.session_state.pop("preview_file_id", None)
            st.session_state.pop("preview_filename", None)
        return

    # Display file info header
    file_type = preview_data.get("file_type", "Data")
    st.caption(f"**{filename}** | Showing: {file_type}")

    # Display data as dataframe
    rows = preview_data.get("rows", [])
    if rows:
        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True, height=400)
    else:
        st.warning("No rows to display")

    # Stats and download section
    st.markdown("---")
    col1, col2, col3 = st.columns([2, 1, 1])

    with col1:
        total_rows = preview_data.get("total_rows", len(rows))
        sample_size = preview_data.get("sample_size", len(rows))
        st.caption(f"Showing {sample_size:,} of {total_rows:,} rows")

    with col2:
        # Direct download button - one click download
        if file_bytes and not download_error:
            st.download_button(
                label="Download Full File",
                data=file_bytes,
                file_name=filename,
                mime="text/csv",
                key="download_csv_button",
                type="primary",
                use_container_width=True,
            )
        else:
            st.button(
                "Download unavailable",
                disabled=True,
                use_container_width=True,
            )

    with col3:
        if st.button("Close", use_container_width=True):
            # Clear the session state to close modal
            # Don't call st.rerun() - it interrupts other ongoing operations
            st.session_state.pop("preview_file_id", None)
            st.session_state.pop("preview_filename", None)


def check_and_show_preview_modal() -> None:
    """
    Check if preview modal should be shown and render it.

    Call this function in the main app to handle modal display.
    """
    if st.session_state.get("preview_file_id"):
        render_preview_modal()
