from typing import Tuple, Optional, List, Dict, Any
from app.core.database import transaction
from app.models import File
from app.repositories.files_respoitory import FilesRepository
from app.services.logging_service import get_logger

logger = get_logger(__name__)


class ProjectManager:
    """Manager for project-related operations."""
    
    def __init__(self, files_repo: FilesRepository):
        self.files_repo = files_repo

    @transaction
    async def get_files_by_user_and_project(self, user_id: str, project_id: str, db) -> Tuple[Optional[List[File]], Optional[str]]:
        """
        Get all files for a specific user/project combination.
        
        Args:
            user_id: The user ID to get files for
            project_id: The project ID to scope files
            db: Database session
            
        Returns:
            Tuple[Optional[List[File]], Optional[str]]: (files_list, error_message)
        """
        try:
            if not project_id:
                return None, "Project ID must be provided to retrieve files"
            
            files = await self.files_repo.find_all({
                "options": {
                    "where": {
                        "user_id": user_id,
                        "project_id": project_id
                    }
                }
            }, db=db)
            
            if isinstance(files, list):
                return files, None
            else:
                return None, f"Unexpected return type from repository: {type(files)}"
                
        except Exception as e:
            logger.error(f"Exception in get_files_by_user_id: {str(e)}")
            return None, f"Error getting files for user: {str(e)}"

    async def get_file_information_by_user_and_project(self, user_id: str, project_id: str) -> Dict[str, Any]:
        """Get file information for the user/project combination using ProjectManager."""
        logger.debug(f"[ProjectManager] Starting file retrieval for user: {user_id}, project: {project_id}")
        try:
            # Use the ProjectManager method
            logger.debug(f"[ProjectManager] Calling ProjectManager.get_files_by_user_and_project for user: {user_id}, project: {project_id}")
            files, error = await self.get_files_by_user_and_project(user_id, project_id, db=None)
            
            if error:
                logger.error(f"[ProjectManager] Error getting files for user {user_id}, project {project_id}: {error}")
                return {
                    "user_id": user_id,
                    "project_id": project_id,
                    "files": [],
                    "error": error
                }
                
            if not files:
                logger.info(f"[ProjectManager] No files found for user {user_id}, project {project_id}")
                return {
                    "user_id": user_id,
                    "project_id": project_id,
                    "files": []
                }
            
            logger.debug(f"[ProjectManager] Found {len(files)} files for user {user_id}, project {project_id}, processing...")
            
            # Convert File objects to dictionary format
            file_list = []
            
            for i, file_obj in enumerate(files):
                logger.debug(f"[ProjectManager] Processing file {i+1}/{len(files)}: {getattr(file_obj, 'original_filename', 'Unknown')}")
                
                file_info = {
                    "file_id": str(file_obj.id),  # Convert UUID to string
                    "filename": file_obj.original_filename,
                    "file_type": file_obj.file_format if hasattr(file_obj, 'file_format') else 'unknown',
                    "status": file_obj.status if hasattr(file_obj, 'status') else 'unknown'
                }
                
                # Extract columns from metadata if available
                if hasattr(file_obj, 'file_metadata') and file_obj.file_metadata:
                    if isinstance(file_obj.file_metadata, dict) and 'columns' in file_obj.file_metadata:
                        file_info["columns"] = file_obj.file_metadata['columns']
                        logger.debug(f"[ProjectManager] Found {len(file_info['columns'])} columns in metadata")
                    else:
                        file_info["columns"] = []
                        logger.debug(f"[ProjectManager] No columns found in metadata")
                else:
                    file_info["columns"] = []
                    logger.debug(f"[ProjectManager] No file_metadata available")
                
                file_list.append(file_info)
                logger.debug(f"[ProjectManager] Processed file: {file_info['filename']} (ID: {file_info['file_id']})")
            
            file_information = {
                "user_id": user_id,
                "project_id": project_id,
                "files": file_list
            }
            
            logger.info(f"[ProjectManager] Successfully retrieved file information for user {user_id}, project {project_id}: {len(file_list)} files")
            logger.debug(f"[ProjectManager] File information structure: {file_information}")
            return file_information
            
        except Exception as e:
            logger.error(f"[ProjectManager] Exception retrieving file information for user {user_id}, project {project_id}: {str(e)}")
            logger.error(f"[ProjectManager] Exception type: {type(e).__name__}")
            return {
                "user_id": user_id,
                "project_id": project_id,
                "files": [],
                "error": str(e)
            }