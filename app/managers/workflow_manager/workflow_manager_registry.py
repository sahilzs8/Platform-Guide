from typing import List, Optional, Tuple
import uuid
from datetime import datetime, timezone

from app.models.workflow import Workflow
from app.managers.base.base_registry import BaseRegistry
from app.repositories.workflow_repository import WorkflowRepository
from app.repositories.workflow_step_repository import WorkflowStepRepository
from app.enums import WorkflowStatus
from app.services.logging_service import get_logger
from .workflow_manager import WorkflowManager

logger = get_logger(__name__)


class WorkflowManagerRegistry(BaseRegistry[WorkflowManager]):
    """
    Registry for managing WorkflowManager instances.
    
    Maps workflow_id to WorkflowManager objects. Supports:
    - Getting existing workflow managers by workflow_id
    - Creating new workflows when new_workflow=True
    
    Pattern follows FileManagerRegistry.
    """
    
    def __init__(self):
        super().__init__()
        self.workflow_repo = WorkflowRepository()
        self.step_repo = WorkflowStepRepository()
    
    async def get_workflow_manager(
        self, 
        user_id: str, 
        workflow_id: Optional[str] = None,
        *,
        new_workflow: bool = False,
        name: Optional[str] = None,
        description: Optional[str] = None,
        project_id: Optional[str] = None,
        db=None
    ) -> Tuple[Optional[WorkflowManager], Optional[str]]:
        """
        Get existing WorkflowManager or create new workflow if new_workflow=True.
        
        Args:
            user_id: User ID (required for ownership/scoping)
            workflow_id: Workflow ID to get manager for. If None/empty and new_workflow=True,
                        a new workflow is created.
            new_workflow: If True and workflow_id is empty, create a new workflow
            name: Name for new workflow (used when new_workflow=True)
            description: Description for new workflow (optional)
            project_id: Project ID for new workflow (optional)
            db: Database session (required for DB operations)
            
        Returns:
            Tuple of (WorkflowManager or None, workflow_id or None)
            - When new workflow is created, returns (manager, new_workflow_id)
            - When existing workflow is loaded, returns (manager, workflow_id)
            - When workflow not found or invalid params, returns (None, workflow_id or None)
            
        Raises:
            ValueError: If db is None when DB operations are needed
        """
        # Case 1: workflow_id is provided
        if workflow_id:
            # Check if already in registry
            if workflow_id in self._managers:
                manager = self._managers[workflow_id]
                # Verify user ownership
                if manager.user_id == user_id:
                    logger.debug(f"Returning cached WorkflowManager for workflow {workflow_id}")
                    return (manager, workflow_id)
                else:
                    logger.warning(
                        f"WorkflowManager for {workflow_id} exists but belongs to different user. "
                        f"Requested: {user_id}, Owner: {manager.user_id}"
                    )
                    return (None, workflow_id)
            
            # Not in registry - load from DB
            if not db:
                raise ValueError(
                    f"Database session required to load workflow {workflow_id}"
                )
            
            manager = await self._create_manager(workflow_id, db, user_id=user_id)
            if manager:
                self.register_manager(workflow_id, manager)
                logger.info(f"Loaded and registered WorkflowManager for workflow {workflow_id}")
                return (manager, workflow_id)
            else:
                logger.warning(f"Could not load workflow {workflow_id} for user {user_id}")
                return (None, workflow_id)
        
        # Case 2: workflow_id is empty
        if not new_workflow:
            logger.warning("workflow_id is empty and new_workflow=False. Cannot proceed.")
            return (None, None)
        
        # Case 3: Create new workflow
        if not db:
            raise ValueError("Database session required to create new workflow")
        
        manager, new_id = await self._create_new_workflow(
            user_id=user_id,
            name=name or "Untitled Workflow",
            description=description,
            project_id=project_id,
            db=db
        )
        
        if manager and new_id:
            self.register_manager(new_id, manager)
            logger.info(f"Created and registered new workflow {new_id} for user {user_id}")
        
        return (manager, new_id)
    
    async def _create_manager(
        self, 
        workflow_id: str, 
        db=None,
        *,
        user_id: Optional[str] = None
    ) -> Optional[WorkflowManager]:
        """
        Create a WorkflowManager by loading workflow from DB.
        
        Signature matches base class (manager_id, db) with user_id as keyword-only.
        This allows BaseRegistry.get_manager() to call this method, though it will
        fail if user_id is not provided (use get_workflow_manager() instead).
        
        Args:
            workflow_id: Workflow ID to load
            db: Database session
            user_id: User ID who must own the workflow (keyword-only, required in practice)
            
        Returns:
            WorkflowManager instance or None if not found/not owned
            
        Raises:
            ValueError: If db or user_id is not provided
        """
        if not db:
            raise ValueError(f"Database session required to create WorkflowManager for {workflow_id}")
        if not user_id:
            raise ValueError(
                f"user_id required to create WorkflowManager for {workflow_id}. "
                "Use get_workflow_manager() instead of get_manager()."
            )
        
        try:
            # Load workflow ensuring user ownership
            workflow = await self.workflow_repo.find_by_id_and_owner(
                workflow_id=workflow_id,
                owner_user_id=user_id,
                db=db
            )
            
            if not workflow:
                logger.warning(
                    f"Workflow {workflow_id} not found or not owned by user {user_id}"
                )
                return None
            
            # Create WorkflowManager
            return WorkflowManager(
                workflow=workflow,
                user_id=user_id,
                workflow_repo=self.workflow_repo,
                step_repo=self.step_repo
            )
            
        except Exception as e:
            logger.error(f"Failed to create WorkflowManager for {workflow_id}: {e}")
            raise
    
    async def _create_new_workflow(
        self,
        user_id: str,
        name: str,
        description: Optional[str],
        project_id: Optional[str],
        db=None
    ) -> Tuple[Optional[WorkflowManager], Optional[str]]:
        """
        Create a new workflow and return its manager.
        
        Args:
            user_id: User ID who will own the workflow
            name: Workflow name
            description: Optional description
            project_id: Optional project ID
            db: Database session
            
        Returns:
            Tuple of (WorkflowManager, new_workflow_id) or (None, None) on failure
            
        Raises:
            ValueError: If db is not provided
        """
        if not db:
            raise ValueError("Database session required to create new workflow")
        
        try:
            new_workflow_id = uuid.uuid4()
            
            now = datetime.now(timezone.utc)
            workflow_data = {
                "workflow_id": new_workflow_id,
                "name": name,
                "description": description,
                "owner_user_id": user_id,
                "project_id": project_id,
                "status": WorkflowStatus.DRAFT.value,
                "created_at": now,
                "updated_at": now,
            }
            
            workflow = await self.workflow_repo.create(
                {"data": workflow_data}, 
                db=db
            )
            
            logger.info(f"Created new workflow {new_workflow_id} for user {user_id}")
            
            # Create WorkflowManager
            manager = WorkflowManager(
                workflow=workflow,
                user_id=user_id,
                workflow_repo=self.workflow_repo,
                step_repo=self.step_repo
            )
            
            return (manager, str(new_workflow_id))
            
        except Exception as e:
            logger.error(f"Failed to create new workflow for user {user_id}: {e}")
            raise
    
    def get_manager_by_workflow_id(
        self, 
        workflow_id: str
    ) -> Optional[WorkflowManager]:
        """
        Get a cached WorkflowManager by workflow_id (no DB lookup).
        
        Args:
            workflow_id: The workflow ID
            
        Returns:
            WorkflowManager if cached, None otherwise
        """
        return self._managers.get(workflow_id)
    
    def remove_workflow_manager(self, workflow_id: str) -> bool:
        """
        Remove a WorkflowManager from the registry.

        Args:
            workflow_id: The workflow ID to remove

        Returns:
            True if removed, False if not found
        """
        return self.remove_manager(workflow_id)

    async def list_workflows(
        self,
        owner_user_id: str,
        project_id: Optional[str],
        db=None,
    ) -> List[Workflow]:
        """
        Retrieve all workflows scoped to owner_user_id and project_id.

        Args:
            owner_user_id: The user ID who owns the workflows
            project_id: The project ID to scope workflows (optional; if None, returns all workflows for the user)
            db: Database session (required)

        Returns:
            List of Workflow records matching the criteria

        Raises:
            ValueError: If db is not provided
        """
        if not db:
            raise ValueError("Database session required to list workflows")

        if project_id is not None and project_id != "":
            return await self.workflow_repo.find_by_owner_and_project(
                owner_user_id=owner_user_id,
                project_id=project_id,
                db=db,
            )
        return await self.workflow_repo.find_by_owner(
            owner_user_id=owner_user_id,
            db=db,
        )
