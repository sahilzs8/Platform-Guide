from typing import List, Optional
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflow_step import WorkflowStep
from app.enums import StepState
from app.core.database import transaction
from .base_repository import BaseRepository


class WorkflowStepRepository(BaseRepository[WorkflowStep]):
    """
    Repository for WorkflowStep model with custom query methods.
    """
    
    def __init__(self):
        super().__init__(WorkflowStep)
    
    async def find_by_workflow(
        self, 
        workflow_id: str, 
        db: AsyncSession
    ) -> List[WorkflowStep]:
        """
        Find all steps for a specific workflow, ordered by step_index.
        
        Args:
            workflow_id: The workflow ID to filter by
            db: Database session
            
        Returns:
            List of WorkflowStep records for the workflow
        """
        return await self.find_all({
            "options": {
                "where": {
                    "workflow_id": workflow_id
                },
                "order_by": [{"field": "step_index", "direction": "asc"}]
            }
        }, db=db)
    
    async def find_active_by_workflow(
        self, 
        workflow_id: str, 
        db: AsyncSession
    ) -> List[WorkflowStep]:
        """
        Find all active steps for a specific workflow, ordered by step_index.
        
        Args:
            workflow_id: The workflow ID to filter by
            db: Database session
            
        Returns:
            List of active WorkflowStep records for the workflow
        """
        return await self.find_all({
            "options": {
                "where": {
                    "workflow_id": workflow_id,
                    "step_state": StepState.ACTIVE.value
                },
                "order_by": [{"field": "step_index", "direction": "asc"}]
            }
        }, db=db)
    
    async def get_next_step_index(
        self, 
        workflow_id: str, 
        db: AsyncSession
    ) -> int:
        """
        Get the next available step_index for a workflow.
        Calculates MAX(step_index) + 1, or 1 if no steps exist.
        
        Args:
            workflow_id: The workflow ID
            db: Database session
            
        Returns:
            Next available step_index (1-based)
        """
        stmt = select(func.coalesce(func.max(WorkflowStep.step_index), 0)).where(
            WorkflowStep.workflow_id == workflow_id
        )
        
        # Apply soft delete filter
        stmt = self._apply_soft_delete_filter(stmt)
        
        result = await db.execute(stmt)
        max_index = result.scalar()
        return (max_index or 0) + 1
    
    async def find_step_by_id_and_workflow(
        self, 
        step_id: str, 
        workflow_id: str, 
        db: AsyncSession
    ) -> Optional[WorkflowStep]:
        """
        Find a step by ID within a specific workflow.
        
        Args:
            step_id: The step ID
            workflow_id: The workflow ID the step must belong to
            db: Database session
            
        Returns:
            WorkflowStep record if found, None otherwise
        """
        return await self.find_one({
            "options": {
                "where": {
                    "step_id": step_id,
                    "workflow_id": workflow_id
                }
            }
        }, db=db)

    @transaction
    async def hard_delete_step(
        self,
        step_id: str,
        workflow_id: str,
        db: AsyncSession,
    ) -> int:
        """
        Permanently delete a step from the database (hard delete).
        Use this when the step should be removed from the table, not soft-deleted.

        Returns:
            Number of rows deleted (0 or 1).
        """
        stmt = delete(WorkflowStep).where(
            WorkflowStep.step_id == step_id,
            WorkflowStep.workflow_id == workflow_id,
        )
        result = await db.execute(stmt)
        await db.commit()
        return result.rowcount
