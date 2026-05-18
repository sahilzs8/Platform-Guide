from app.models.file import File
from .base_repository import BaseRepository
from typing import Optional, TypedDict

class FindFileScopedOpts(TypedDict):
    file_id: str
    user_id: str
    group_level_id: str

class FindFilesBulkScopedOpts(TypedDict):
    file_ids: list[str]
    user_id: str
    group_level_id: str

class FilesRepository(BaseRepository[File]):
    def __init__(self):
        super().__init__(File) 
        
    async def find_file_by_id_scoped(self, opts: FindFileScopedOpts, db) -> Optional[File]:
        """
        Find a file by ID scoped to user and group level for security.
        
        Args:
            opts: Options containing:
                - file_id: The unique file identifier
                - user_id: The user ID who owns the file  
                - group_level_id: The group level ID for verification
            db: Database session
            
        Returns:
            File record if found and owned by user, None otherwise
        """
        return await self.find_one({
            "options": {
                "where": {
                    "id": opts["file_id"],
                    "user_id": opts["user_id"],
                    "group_level_id": opts["group_level_id"]
                }
            }
        }, db=db)
    
    async def find_files_bulk_scoped(self, opts: FindFilesBulkScopedOpts, db) -> list[File]:
        """
        Find multiple files by IDs scoped to user and group level for security.
        
        Args:
            opts: Options containing:
                - file_ids: List of file identifiers
                - user_id: The user ID who owns the files  
                - group_level_id: The group level ID for verification
            db: Database session
            
        Returns:
            List of File records that exist and are owned by the user
        """
        return await self.find_all({
            "options": {
                "where": {
                    "id": {"in": opts["file_ids"]},
                    "user_id": opts["user_id"],
                    "group_level_id": opts["group_level_id"]
                }
            }
        }, db=db)
    
    async def update_status_by_id(self, file_id: str, status: str, db) -> bool:
        """
        Update file status by ID using base repository update method.
        
        Args:
            file_id: The unique file identifier
            status: New status value
            db: Database session
            
        Returns:
            True if file was updated, False otherwise
        """
        result = await self.update({
            "data": {"status": status},
            "options": {
                "where": {"id": file_id}
            }
        }, db=db)
        
        return result > 0
