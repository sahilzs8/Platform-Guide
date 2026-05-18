from typing import Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.file import File
from app.models.recon_configurations import ReconConfiguration

from .base_repository import BaseRepository

class ReconConfigurationsRepository(BaseRepository[ReconConfiguration]):
    def __init__(self):
        super().__init__(ReconConfiguration) 
        
    async def find_by_id(
        self,
        id: str,
        db: AsyncSession,
        created_by: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Optional[ReconConfiguration]:
        """Find reconciliation configuration by ID with optional ownership scoping."""
        stmt = select(self.model).where(self.model.id == id)

        if self._should_apply_soft_delete_filter():
            stmt = stmt.where(self.model.active_filter())

        if created_by:
            stmt = stmt.where(self.model.created_by == created_by)

        if project_id:
            file1 = aliased(File)
            file2 = aliased(File)
            stmt = (
                stmt.join(file1, self.model.sample_file_id_1 == file1.id)
                .join(file2, self.model.sample_file_id_2 == file2.id)
                .where(and_(file1.project_id == project_id, file2.project_id == project_id))
            )

        result = await db.execute(stmt)
        return result.scalars().first()

    async def find_by_file_id(
        self,
        file_id: str,
        db: AsyncSession,
        created_by: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Optional[ReconConfiguration]:
        """
        Find reconciliation configuration by a single file ID.
        Searches both sample_file_id_1 and sample_file_id_2 fields.

        Args:
            file_id: File ID to search for
            db: Database session
            created_by: Optional user scope (created_by)
            project_id: Optional project scope (matched via both sample files)

        Returns:
            ReconConfiguration if found, None otherwise
        """
        stmt = select(self.model).where(
            or_(
                self.model.sample_file_id_1 == file_id,
                self.model.sample_file_id_2 == file_id,
            )
        )

        if self._should_apply_soft_delete_filter():
            stmt = stmt.where(self.model.active_filter())

        if created_by:
            stmt = stmt.where(self.model.created_by == created_by)

        if project_id:
            file1 = aliased(File)
            file2 = aliased(File)
            stmt = (
                stmt.join(file1, self.model.sample_file_id_1 == file1.id)
                .join(file2, self.model.sample_file_id_2 == file2.id)
                .where(and_(file1.project_id == project_id, file2.project_id == project_id))
            )

        stmt = stmt.order_by(self.model.updated_at.desc()).limit(1)
        result = await db.execute(stmt)
        return result.scalars().first()


    async def find_by_files_ids(
        self,
        file_id_1: str,
        file_id_2: str,
        db: AsyncSession,
        created_by: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Optional[ReconConfiguration]:
        """
        Find reconciliation configuration by two file IDs.
        Handles both file order combinations (file1, file2) or (file2, file1).

        Args:
            file_id_1: First file ID
            file_id_2: Second file ID
            db: Database session
            created_by: Optional user scope (created_by)
            project_id: Optional project scope (matched via both sample files)

        Returns:
            ReconConfiguration if found, None otherwise
        """
        stmt = select(self.model).where(
            or_(
                and_(
                    self.model.sample_file_id_1 == file_id_1,
                    self.model.sample_file_id_2 == file_id_2,
                ),
                and_(
                    self.model.sample_file_id_1 == file_id_2,
                    self.model.sample_file_id_2 == file_id_1,
                ),
            )
        )

        if self._should_apply_soft_delete_filter():
            stmt = stmt.where(self.model.active_filter())

        if created_by:
            stmt = stmt.where(self.model.created_by == created_by)

        if project_id:
            file1 = aliased(File)
            file2 = aliased(File)
            stmt = (
                stmt.join(file1, self.model.sample_file_id_1 == file1.id)
                .join(file2, self.model.sample_file_id_2 == file2.id)
                .where(and_(file1.project_id == project_id, file2.project_id == project_id))
            )

        stmt = stmt.order_by(self.model.updated_at.desc()).limit(1)
        result = await db.execute(stmt)
        return result.scalars().first()
