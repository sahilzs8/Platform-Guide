from typing import Optional

from app.models.projects import Project
from .base_repository import BaseRepository


class ProjectsRepository(BaseRepository[Project]):
    """Repository for interacting with Project records."""

    def __init__(self) -> None:
        super().__init__(Project)

    async def find_by_project_id(self, project_id: str, db) -> Optional[Project]:
        """Lookup a project by its project_id."""
        return await self.find_one(
            {
                "options": {
                    "where": {
                        "project_id": project_id,
                    }
                }
            },
            db=db,
        )

