from typing import Optional
from app.managers.base.base_registry import BaseRegistry
from .recon_manager import ReconManager
from app.repositories.dependencies import get_reconciliation_jobs_repository, get_recon_configurations_repository
from app.services.logging_service import get_logger

logger = get_logger(__name__)

class ReconManagerRegistry(BaseRegistry[ReconManager]):
    """
    Registry for managing ReconManager instances.
    Maps job_id to ReconManager objects.
    """
    
    def __init__(self):
        super().__init__()
        self.reconciliation_jobs_repo = get_reconciliation_jobs_repository()
        self.recon_configurations_repo = get_recon_configurations_repository()

    async def get_recon_manager(self, job_id: str, create_if_not_exists: bool = False, db=None) -> Optional[ReconManager]:
        """
        Get existing ReconManager instance or create new one if create_if_not_exists is True.
        
        Args:
            job_id: Unique job identifier
            create_if_not_exists: If True, create new instance if one doesn't exist
            db: Database session (required if create_if_not_exists=True)
            
        Returns:
            ReconManager instance or None if not found and create_if_not_exists is False
        """
        return await super().get_manager(job_id, create_if_not_exists, db)
    
    def get_recon_manager_sync(self, job_id: str, create_if_not_exists: bool = False, db=None) -> Optional[ReconManager]:
        """
        Synchronous wrapper for get_recon_manager method.
        Uses asyncio to run the async method in sync contexts.

        Args:
            job_id: Unique job identifier
            db: Database session (optional, required if create_if_not_exists=True)
            create_if_not_exists: If True, create new instance if one doesn't exist
            
        Returns:
            ReconManager instance or None if not found and create_if_not_exists is False
        """
        try:
            # Use asyncio to run the async method
            import asyncio
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                manager = loop.run_until_complete(
                    self.get_recon_manager(job_id, create_if_not_exists, db)
                )
                return manager
            finally:
                loop.close()
        except Exception as e:
            logger.error(f"Error in get_recon_manager_sync: {e}")
            return None
    
    async def _create_manager(self, job_id: str, db=None) -> Optional[ReconManager]:
        """
        Create a new ReconManager instance by fetching job record and config from database.
        
        Args:
            job_id: Unique job identifier
            db: Database session (required for database operations)
            
        Returns:
            New ReconManager instance or None if creation failed
            
        Raises:
            Exception: If database operation fails (propagate error, no fallback)
        """
        if not db:
            raise ValueError(f"Database session required to create ReconManager for job_id: {job_id}")
            
        try:
            # Fetch reconciliation job record from database
            job_record = await self.reconciliation_jobs_repo.find_one({
                "options": {"where": {"id": job_id}}
            }, db=db)
            
            if not job_record:
                logger.warning(f"Reconciliation job record not found for job_id: {job_id}")
                return None
            
            # Fetch reconciliation configuration using the recon_config_id from the job record
            recon_config = await self.recon_configurations_repo.find_one({
                "options": {"where": {"id": job_record.recon_config_id}}
            }, db=db)
            
            if not recon_config:
                logger.warning(f"Reconciliation configuration not found for recon_config_id: {job_record.recon_config_id}")
                return None
            
            # Create and return new ReconManager instance with configurations repository
            return ReconManager(
                job_record=job_record,
                recon_config=recon_config,
                configurations_repo=self.recon_configurations_repo
            )
            
        except Exception as e:
            logger.error(f"Failed to create ReconManager for job_id {job_id}: {e}")
            # Propagate error - no fallback mechanism
            raise Exception(f"Failed to create ReconManager for job_id {job_id}: {str(e)}")
