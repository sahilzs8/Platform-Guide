from .project_service import ProjectService


def get_project_service() -> ProjectService:
    """Dependency to get ProjectService instance"""
    from app.repositories.dependencies import get_projects_repository

    projects_repo = get_projects_repository()
    return ProjectService(projects_repo=projects_repo)


__all__ = ["get_project_service"]
