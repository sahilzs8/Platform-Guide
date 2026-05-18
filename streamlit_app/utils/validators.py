"""
Input validation utilities for the Streamlit application
"""
from typing import Tuple, Optional
import os
from streamlit_app.config import MAX_FILE_SIZE_BYTES, ALLOWED_FILE_TYPES


def validate_user_id(user_id: str) -> Tuple[bool, Optional[str]]:
    """
    Validate user ID input

    Args:
        user_id: User ID string to validate

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not user_id or not user_id.strip():
        return False, "User ID cannot be empty"

    if len(user_id.strip()) < 3:
        return False, "User ID must be at least 3 characters long"

    return True, None


def validate_project_id(project_id: str) -> Tuple[bool, Optional[str]]:
    """
    Validate project ID input

    Args:
        project_id: Project ID string to validate

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not project_id or not project_id.strip():
        return False, "Project ID cannot be empty"

    if len(project_id.strip()) < 3:
        return False, "Project ID must be at least 3 characters long"

    return True, None


def validate_file(file_name: str, file_size: int) -> Tuple[bool, Optional[str]]:
    """
    Validate uploaded file

    Args:
        file_name: Name of the uploaded file
        file_size: Size of the file in bytes

    Returns:
        Tuple of (is_valid, error_message)
    """
    # Check file extension
    file_ext = os.path.splitext(file_name)[1].lower().lstrip('.')
    if file_ext not in ALLOWED_FILE_TYPES:
        return False, f"Only {', '.join(ALLOWED_FILE_TYPES).upper()} files are allowed"

    # Check file size
    if file_size > MAX_FILE_SIZE_BYTES:
        max_size_mb = MAX_FILE_SIZE_BYTES / (1024 * 1024)
        return False, f"File size exceeds maximum allowed size of {max_size_mb:.0f}MB"

    if file_size == 0:
        return False, "File is empty"

    return True, None


def validate_chat_message(message: str) -> Tuple[bool, Optional[str]]:
    """
    Validate chat message input

    Args:
        message: Chat message string to validate

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not message or not message.strip():
        return False, "Message cannot be empty"

    if len(message.strip()) > 10000:
        return False, "Message is too long (max 10,000 characters)"

    return True, None
