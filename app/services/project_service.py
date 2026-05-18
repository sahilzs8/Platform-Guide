from datetime import datetime, timezone
from typing import Optional

from app.core.database import transaction
from app.models.projects import Project
from app.repositories.projects_repository import ProjectsRepository
from app.services.logging_service import get_logger

logger = get_logger(__name__)


class ProjectService:
    """Service layer for project related operations."""

    def __init__(self, projects_repo: ProjectsRepository) -> None:
        self.projects_repo = projects_repo

    @transaction
    async def ensure_project_exists(
        self,
        project_id: str,
        user_id: str,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        db=None,
    ) -> Project:
        """
        Ensure that a project record exists for the provided identifiers.

        Returns the existing project if found; otherwise creates a new project with
        default attributes and returns it.
        """
        if not project_id:
            raise ValueError("project_id must be provided")
        if not user_id:
            raise ValueError("user_id must be provided")

        logger.debug(
            "Ensuring project exists for project_id=%s user_id=%s", project_id, user_id
        )

        existing_project = await self.projects_repo.find_by_project_id(
            project_id, db=db
        )

        if existing_project:
            return existing_project

        now = datetime.now(timezone.utc)
        project_data = {
            "project_id": project_id,
            "user_id": user_id,
            "project_name": name or "Untitled Project",
            "description": description,
            "status": "active",
            "created_at": now,
            "updated_at": now,
        }

        logger.info(
            "Creating new project record for project_id=%s user_id=%s", project_id, user_id
        )

        return await self.projects_repo.create({"data": project_data}, db=db)

