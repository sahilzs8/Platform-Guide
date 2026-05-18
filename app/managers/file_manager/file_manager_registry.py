from typing import Optional
from app.managers.base.base_registry import BaseRegistry
from .file_manager import FileManager
from app.repositories.dependencies import get_files_repository, get_configurations_repository, get_recon_configurations_repository
from app.services.dependencies import get_s3_service
from app.services.logging_service import get_logger

logger = get_logger(__name__)

class FileManagerRegistry(BaseRegistry[FileManager]):
    """
    Registry for managing FileManager instances.
    Maps file_id to FileManager objects.
    """
    
    def __init__(self):
        super().__init__()
        self.file_repo = get_files_repository()
        self.configuration_repo = get_configurations_repository()
        self.recon_configuration_repo = get_recon_configurations_repository()
        self.s3_service = get_s3_service()

    async def get_file_manager(self, user_id: str, file_id: str, create_if_not_exists: bool = False, db=None) -> Optional[FileManager]:
        """
        Get existing FileManager or create new one if create_if_not_exists is True.
        
        Args:
            file_id: Unique file identifier
            db: Database session (optional, required if create_if_not_exists=True)
            create_if_not_exists: If True, create new instance if one doesn't exist
            
        Returns:
            FileManager instance or None if not found and create_if_not_exists is False
            
        Raises:
            Exception: If database operation fails (no fallback)
        """

        logger.info(
            "[FileManagerRegistry] get_file_manager:start user_id=%s file_id=%s create_if_not_exists=%s",
            user_id,
            file_id,
            create_if_not_exists,
        )
        # If manager exists, return it regardless of create_if_not_exists flag

        if file_id in self._managers:
            file_manager = self._managers[file_id]
            if file_manager.file_record.user_id == user_id:
                logger.info("[FileManagerRegistry] get_file_manager:cache_hit file_id=%s", file_id)
                return self._managers[file_id]
            else:
                logger.warning(f"File manager for file_id {file_id} does not belong to user_id {user_id}")
                return None
        
        # If manager doesn't exist and we're not supposed to create one, return None
        if not create_if_not_exists:
            return None
            
        # Create new manager, register it, and return it
        new_manager = await self._create_manager(user_id, file_id, db)
        if new_manager:
            self.register_manager(file_id, new_manager)
            logger.info("[FileManagerRegistry] get_file_manager:created file_id=%s", file_id)
            return new_manager
        
        logger.warning("[FileManagerRegistry] get_file_manager:not_found file_id=%s", file_id)
        return None
    
    async def _create_manager(self, user_id: str, file_id: str, db=None) -> Optional[FileManager]:
        """
        Create a new FileManager instance by fetching file record from database.
        
        Args:
            file_id: Unique file identifier
            user_id: Unique user identifier
            db: Database session (required for database operations)
            
        Returns:
            New FileManager instance or None if creation failed
            
        Raises:
            Exception: If database operation fails (propagate error, no fallback)
        """
        if not db:
            raise ValueError(f"Database session required to create FileManager for file_id: {file_id}")
            
        try:
            # Fetch file record from database
            file_record = await self.file_repo.find_one({
                "options": {"where": {"id": file_id, "user_id": user_id}}
            }, db=db)
            
            if not file_record:
                logger.warning(f"File record not found for file_id: {file_id}")
                return None
            
            # Create and return new FileManager instance with configurations repository
            return FileManager(
                file_record=file_record,
                s3_service=self.s3_service,
                configurations_repo=self.configuration_repo,
                recon_configurations_repo=self.recon_configuration_repo
            )
            
        except Exception as e:
            logger.error(f"Failed to create FileManager for file_id {file_id}: {e}")
            # Propagate error - no fallback mechanism
            raise Exception(f"Failed to create FileManager for file_id {file_id}: {str(e)}")
