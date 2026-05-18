"""
User Buddy Plugin

This module contains the User Buddy plugin that handles file information management
and user context. This functionality was moved from the ETL plugin to the User Buddy agent.
"""

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.plugins.base_plugin import BasePlugin
from app.services.logging_service import get_logger
from app.managers.project_manager import ProjectManager
from app.repositories.dependencies import get_files_repository
from google.genai.types import Content, Part
from app.services.llm_logger import log_llm_input
logger = get_logger(__name__)


class UserBuddyPlugin(BasePlugin):
    """
    User Buddy Plugin for managing user context and file information.
    
    This plugin handles the file information management that was previously
    handled by the ETL plugin. It provides user context and file information
    to the User Buddy agent.
    """

    def __init__(
        self,
        user_id: str,
        project_id: str,
        group_id: str = "0",
        group_level_id: str = "500",
        user_id_int: int = None,
        chat_id_int: int = None,
        group_id_int: int = 0,
        group_level_id_int: int = 0,
        file_information: dict = None,
        request_message_id: str = None
    ) -> None:
        """
        Initialize the User Buddy plugin with user and project context.

        Args:
            user_id: User identifier (string for internal use)
            project_id: Project identifier (string for internal use)
            group_id: Group identifier (string for internal use)
            group_level_id: Group level identifier (string for internal use)
            user_id_int: User ID (integer for governance)
            chat_id_int: Chat ID (integer for governance)
            group_id_int: Group ID (integer for governance)
            group_level_id_int: Group level ID (integer for governance)
            file_information: Optional pre-fetched file information
            request_message_id: Original request message ID to echo back
        """
        super().__init__(name="user_buddy_plugin")
        self.user_id = user_id
        self.project_id = project_id
        self.group_id = group_id
        self.group_level_id = group_level_id
        self.user_id_int = user_id_int
        self.chat_id_int = chat_id_int
        self.group_id_int = group_id_int
        self.group_level_id_int = group_level_id_int
        self.request_message_id = request_message_id
        files_repo = get_files_repository()
        self.project_manager = ProjectManager(files_repo)
        logger.info(f"[User Buddy Plugin] Initialized for user: {self.user_id}, project: {self.project_id}")

    async def before_agent_callback(
        self, *, agent: BaseAgent, callback_context: CallbackContext
    ) -> None:
        """
        Get file information using User ID and store user context and file information in State.
        
        This method retrieves file information for the user and stores it in the
        callback context state for use by the User Buddy agent.
        
        Args:
            agent: The agent instance
            callback_context: Callback context containing state
        """
        logger.info(f"[User Buddy Plugin] Agent name: {agent.name if hasattr(agent, 'name') else 'Unknown'}")
        
        # Get file information using User ID
        logger.debug(f"[User Buddy Plugin] Fetching file information for user: {self.user_id}")
        file_information = await self.project_manager.get_file_information_by_user_and_project(self.user_id, self.project_id)

        # Store user context and file information in State
        # Store BOTH string versions (for internal use) and integer versions (for governance)
        callback_context.state.update({
            # String versions for internal use (agents, services, DB)
            "user_id": self.user_id,
            "project_id": self.project_id,
            "group_id": self.group_id,
            "group_level_id": self.group_level_id,

            # Integer versions for governance publishing
            "user_id_int": self.user_id_int,
            "chat_id_int": self.chat_id_int,
            "group_id_int": self.group_id_int,
            "group_level_id_int": self.group_level_id_int,

            # Request message ID to echo back
            "request_message_id": self.request_message_id,

            "file_information": file_information,
            "user_buddy_plugin_active": True,
        })
        logger.info("********** Callback context state **********", callback_context.state.to_dict())
        logger.info(f"[User Buddy Plugin] Successfully injected User Buddy context for user {self.user_id}")
        logger.info(f"[User Buddy Plugin] File information retrieved: {len(file_information.get('files', []))} files found")
        logger.info(f"[User Buddy Plugin] before_agent_callback completed for user: {self.user_id}")

    async def before_model_callback(
        self, *, callback_context: CallbackContext, llm_request: LlmRequest
    ) -> None:
        """Inject file information into the LLM input before model execution."""
        logger.info(f"[User Buddy Plugin] before_model_callback started for user: {self.user_id}")
        
        # Get file information from session state
        session_state = callback_context.state.to_dict()
        file_information = session_state.get('file_information', {})
        files = file_information.get('files', [])
        logger.info(f"[User Buddy Plugin] Get File information from session state: {file_information}")
        
        # Validate that files are available - this is required
        if not files or len(files) == 0:
            return
            error_msg = "No files found for user"
            logger.error(f"[User Buddy Plugin] {error_msg}")
            raise ValueError(error_msg)
        
        # Add all available files to the LLM input
        files_info = []
        for i, file in enumerate(files, 1):
            file_id = file.get('file_id')
            filename = file.get('filename')
            status = file.get('status')
            
            if file_id:  # Only include files with valid file_id
                files_info.append(f"File {i}: ID={file_id}, Name={filename}, Status={status}")
                logger.info(f"[User Buddy Plugin] File {i}: ID={file_id}, Name={filename}, Status={status}")
        
        if not files_info:
            error_msg = "No valid files found (all files missing file_id)"
            logger.error(f"[User Buddy Plugin] {error_msg}")
            raise ValueError(error_msg)
        
        # Add all file information to the LLM input
        file_info_content = Content(
            role="user",
            parts=[Part(text="Available Files:\n" + "\n".join(files_info))]
        )

        llm_request.contents.append(file_info_content)
        log_llm_input("Available Files:\n" + "\n".join(files_info), "UserBuddy")

        logger.info(f"[User Buddy Plugin] Injected {len(files_info)} files to LLM input")
        logger.info(f"[User Buddy Plugin] before_model_callback completed for user: {self.user_id}")

    async def after_tool_callback(
        self, *, tool_context=None, **_kwargs
    ) -> None:
        """
        Refresh file information from database after tool calls complete.

        This ensures the session state stays synchronized with database changes
        made by tools like etl_master_tool or sql_agent_tool.
        """
        logger.info(f"[User Buddy Plugin] after_tool_callback started for user: {self.user_id}")

        try:
            if not tool_context:
                logger.debug("[User Buddy Plugin] No tool context available")
                return

            # Refresh file information from database to get latest status
            logger.debug("[User Buddy Plugin] Refreshing file information after tool execution")
            file_information = await self.project_manager.get_file_information_by_user_and_project(self.user_id, self.project_id)

            # Update session state with fresh file information
            if hasattr(tool_context, 'state'):
                tool_context.state.update({
                    "file_information": file_information
                })
            else:
                logger.warning("[User Buddy Plugin] Tool context has no state attribute")
                return

            files = file_information.get('files', [])
            logger.info(f"[User Buddy Plugin] Refreshed file information: {len(files)} files")

            # Log updated file statuses for debugging
            for i, file in enumerate(files, 1):
                logger.info(
                    f"[User Buddy Plugin] File {i} after refresh: "
                    f"ID={file.get('file_id')}, Name={file.get('filename')}, Status={file.get('status')}"
                )

            logger.info("[User Buddy Plugin] after_tool_callback completed - file information refreshed")

        except Exception as e:
            logger.error(f"[User Buddy Plugin] Error refreshing file information: {str(e)}", exc_info=True)
