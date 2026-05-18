from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflow import Workflow
from .base_repository import BaseRepository


class WorkflowRepository(BaseRepository[Workflow]):
    """
    Repository for Workflow model with custom query methods.
    """
    
    def __init__(self):
        super().__init__(Workflow)
    
    async def find_by_owner(
        self, 
        owner_user_id: str, 
        db: AsyncSession
    ) -> List[Workflow]:
        """
        Find all workflows owned by a specific user.
        
        Args:
            owner_user_id: The user ID to filter by
            db: Database session
            
        Returns:
            List of Workflow records owned by the user
        """
        return await self.find_all({
            "options": {
                "where": {
                    "owner_user_id": owner_user_id
                }
            }
        }, db=db)
    
    async def find_by_owner_and_project(
        self, 
        owner_user_id: str, 
        project_id: str, 
        db: AsyncSession
    ) -> List[Workflow]:
        """
        Find all workflows owned by a user within a specific project.
        
        Args:
            owner_user_id: The user ID to filter by
            project_id: The project ID to filter by
            db: Database session
            
        Returns:
            List of Workflow records matching the criteria
        """
        return await self.find_all({
            "options": {
                "where": {
                    "owner_user_id": owner_user_id,
                    "project_id": project_id
                }
            }
        }, db=db)
    
    async def find_by_id_and_owner(
        self, 
        workflow_id: str, 
        owner_user_id: str, 
        db: AsyncSession
    ) -> Optional[Workflow]:
        """
        Find a workflow by ID ensuring the user is the owner.
        
        Args:
            workflow_id: The workflow ID
            owner_user_id: The user ID who must own the workflow
            db: Database session
            
        Returns:
            Workflow record if found and owned by user, None otherwise
        """
        return await self.find_one({
            "options": {
                "where": {
                    "workflow_id": workflow_id,
                    "owner_user_id": owner_user_id
                }
            }
        }, db=db)
    
    async def find_with_steps(
        self, 
        workflow_id: str, 
        owner_user_id: str, 
        db: AsyncSession
    ) -> Optional[Workflow]:
        """
        Find a workflow by ID with steps eagerly loaded.
        
        Args:
            workflow_id: The workflow ID
            owner_user_id: The user ID who must own the workflow
            db: Database session
            
        Returns:
            Workflow record with steps loaded if found, None otherwise
        """
        stmt = select(Workflow).options(
            selectinload(Workflow.steps)
        ).where(
            Workflow.workflow_id == workflow_id,
            Workflow.owner_user_id == owner_user_id
        )
        
        # Apply soft delete filter
        stmt = self._apply_soft_delete_filter(stmt)
        
        result = await db.execute(stmt)
        return result.scalar_one_or_none()
