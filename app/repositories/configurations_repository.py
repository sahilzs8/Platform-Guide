from app.models.configuration import Configuration
from .base_repository import BaseRepository
from typing import Optional, TypedDict, List

class FindConfigByFileIdOpts(TypedDict):
    file_id: str
    config_type: str

class ConfigurationsRepository(BaseRepository[Configuration]):
    def __init__(self):
        super().__init__(Configuration)
        
    async def find_config_by_file_id_and_type(self, opts: FindConfigByFileIdOpts, db) -> Optional[Configuration]:
        """
        Find a configuration by file_id and config_type.
        
        Args:
            opts: Options containing:
                - file_id: The unique file identifier
                - config_type: The type of configuration to find
            db: Database session
            
        Returns:
            Configuration record if found, None otherwise
        """
        return await self.find_one({
            "options": {
                "where": {
                    "file_id": opts["file_id"],
                    "config_type": opts["config_type"]
                }
            }
        }, db=db)
    
    async def find_configs_by_file_id(self, file_id: str, db) -> List[Configuration]:
        """
        Find all configurations for a file.
        
        Args:
            file_id: The unique file identifier
            db: Database session
            
        Returns:
            List of Configuration records
        """
        return await self.find_all({
            "options": {
                "where": {
                    "file_id": file_id
                }
            }
        }, db=db)
        