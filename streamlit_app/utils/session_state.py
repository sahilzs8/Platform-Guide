"""
Session state management utilities for the Streamlit application
"""
import streamlit as st
from typing import Any, Optional, List, Dict
from streamlit_app.config import (
    SESSION_USER_ID,
    SESSION_PROJECT_ID,
    SESSION_GROUP_ID,
    SESSION_GROUP_LEVEL_ID,
    SESSION_CHAT_HISTORY,
    SESSION_UPLOADED_FILES,
    SESSION_IS_PROCESSING,
    SESSION_INITIALIZED,
    DEFAULT_GROUP_ID,
    DEFAULT_GROUP_LEVEL_ID,
)


def initialize_session_state() -> None:
    """
    Initialize all session state variables with default values
    """
    if SESSION_INITIALIZED not in st.session_state:
        st.session_state[SESSION_INITIALIZED] = True
        st.session_state[SESSION_USER_ID] = None
        st.session_state[SESSION_PROJECT_ID] = None
        st.session_state[SESSION_GROUP_ID] = DEFAULT_GROUP_ID
        st.session_state[SESSION_GROUP_LEVEL_ID] = DEFAULT_GROUP_LEVEL_ID
        st.session_state[SESSION_CHAT_HISTORY] = []
        st.session_state[SESSION_UPLOADED_FILES] = []
        st.session_state[SESSION_IS_PROCESSING] = False


def is_logged_in() -> bool:
    """
    Check if user has provided credentials

    Returns:
        True if user_id and project_id are set
    """
    return (
        st.session_state.get(SESSION_USER_ID) is not None
        and st.session_state.get(SESSION_PROJECT_ID) is not None
    )


def set_user_credentials(user_id: str, project_id: str, group_id: Optional[str] = None, group_level_id: Optional[str] = None) -> None:
    """
    Set user credentials in session state

    Args:
        user_id: User identifier
        project_id: Project identifier
        group_id: Optional group identifier
        group_level_id: Optional group level identifier
    """
    st.session_state[SESSION_USER_ID] = user_id
    st.session_state[SESSION_PROJECT_ID] = project_id
    if group_id:
        st.session_state[SESSION_GROUP_ID] = group_id
    if group_level_id:
        st.session_state[SESSION_GROUP_LEVEL_ID] = group_level_id


def get_user_credentials() -> Dict[str, str]:
    """
    Get user credentials from session state

    Returns:
        Dictionary with user_id, project_id, group_id, group_level_id
    """
    return {
        "user_id": st.session_state.get(SESSION_USER_ID),
        "project_id": st.session_state.get(SESSION_PROJECT_ID),
        "group_id": st.session_state.get(SESSION_GROUP_ID, DEFAULT_GROUP_ID),
        "group_level_id": st.session_state.get(SESSION_GROUP_LEVEL_ID, DEFAULT_GROUP_LEVEL_ID),
    }


def clear_session() -> None:
    """
    Clear all session state (logout)
    """
    st.session_state[SESSION_USER_ID] = None
    st.session_state[SESSION_PROJECT_ID] = None
    st.session_state[SESSION_CHAT_HISTORY] = []
    st.session_state[SESSION_UPLOADED_FILES] = []
    st.session_state[SESSION_IS_PROCESSING] = False


def add_chat_message(role: str, content: str, metadata: Optional[Dict[str, Any]] = None) -> None:
    """
    Add a message to chat history

    Args:
        role: Message role ('user' or 'assistant')
        content: Message content
        metadata: Optional metadata dictionary
    """
    message = {
        "role": role,
        "content": content,
        "metadata": metadata or {}
    }
    st.session_state[SESSION_CHAT_HISTORY].append(message)


def get_chat_history() -> List[Dict[str, Any]]:
    """
    Get chat history

    Returns:
        List of chat messages
    """
    return st.session_state.get(SESSION_CHAT_HISTORY, [])


def clear_chat_history() -> None:
    """
    Clear all chat messages
    """
    st.session_state[SESSION_CHAT_HISTORY] = []


def set_processing(is_processing: bool) -> None:
    """
    Set processing state

    Args:
        is_processing: True if processing, False otherwise
    """
    st.session_state[SESSION_IS_PROCESSING] = is_processing


def is_processing() -> bool:
    """
    Check if currently processing

    Returns:
        True if processing or if a message is pending processing
    """
    return st.session_state.get(SESSION_IS_PROCESSING, False) or "pending_user_message" in st.session_state


def add_uploaded_file(file_info: Dict[str, Any]) -> None:
    """
    Add uploaded file info to session state

    Args:
        file_info: Dictionary with file information (file_id, filename, etc.)
    """
    st.session_state[SESSION_UPLOADED_FILES].append(file_info)


def get_uploaded_files() -> List[Dict[str, Any]]:
    """
    Get list of uploaded files

    Returns:
        List of uploaded file information
    """
    return st.session_state.get(SESSION_UPLOADED_FILES, [])


def clear_uploaded_files() -> None:
    """
    Clear all uploaded files
    """
    st.session_state[SESSION_UPLOADED_FILES] = []
