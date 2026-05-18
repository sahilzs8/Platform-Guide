"""
Configuration settings for the Streamlit application
"""
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Backend API Configuration
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
# API_TIMEOUT = int(os.getenv("API_TIMEOUT", "600"))
API_TIMEOUT=900  # Set default timeout to 900 seconds (15 minutes)
# File Upload Configuration
MAX_FILES = 20  # Maximum files per project
MAX_FILE_SIZE_MB = 100
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
ALLOWED_FILE_TYPES = ["csv"]

# UI Configuration
APP_TITLE = "Zen Statement"
APP_ICON = "💎"
PAGE_LAYOUT = "wide"

# Session State Keys
SESSION_USER_ID = "user_id"
SESSION_PROJECT_ID = "project_id"
SESSION_GROUP_ID = "group_id"
SESSION_GROUP_LEVEL_ID = "group_level_id"
SESSION_CHAT_HISTORY = "chat_history"
SESSION_UPLOADED_FILES = "uploaded_files"
SESSION_IS_PROCESSING = "is_processing"
SESSION_INITIALIZED = "initialized"

# Group Configuration (default values - can be overridden)
DEFAULT_GROUP_NAME = os.getenv("DEFAULT_GROUP_NAME", "default_group")
DEFAULT_GROUP_LEVEL_NAME = os.getenv("DEFAULT_GROUP_LEVEL_NAME", "default_level")
DEFAULT_GROUP_ID = os.getenv("DEFAULT_GROUP_ID", "500") # hard coded to 500 for now 
DEFAULT_GROUP_LEVEL_ID = os.getenv("DEFAULT_GROUP_LEVEL_ID", "500") # hard coded to 500 for now 

# Chat Configuration
MAX_CHAT_MESSAGES_DISPLAY = 100
THINKING_MESSAGE = "Thinking..."
