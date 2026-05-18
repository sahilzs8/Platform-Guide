from app.models.reconciliation_jobs import ReconciliationJob
from .base_repository import BaseRepository
from typing import Optional, TypedDict

class FindReconJobScopedOpts(TypedDict):
    job_id: str
    user_id: str
    group_level_id: str

class ReconciliationJobRepository(BaseRepository[ReconciliationJob]):
    def __init__(self):
        super().__init__(ReconciliationJob) 
    
    async def find_recon_job_by_id_scoped(self, opts: FindReconJobScopedOpts, db) -> Optional[ReconciliationJob]:
        """
        Find a reconciliation job by ID scoped to user and group level for security.
        
        Args:
            opts: Options containing:
                - job_id: The unique job identifier
                - user_id: The user ID who owns the job  
                - group_level_id: The group level ID for verification
            db: Database session
            
        Returns:
            ReconciliationJob record if found and owned by user, None otherwise
        """
        return await self.find_one({
            "options": {
                "where": {
                    "id": opts["job_id"],
                    "user_id": opts["user_id"],
                    "group_level_id": opts["group_level_id"]
                }
            }
        }, db)