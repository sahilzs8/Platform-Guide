from .files_respoitory import FilesRepository
from .projects_repository import ProjectsRepository


def get_files_repository() -> FilesRepository:
    """Dependency to get FilesRepository instance"""
    return FilesRepository()


def get_projects_repository() -> ProjectsRepository:
    """Dependency to get ProjectsRepository instance"""
    return ProjectsRepository()


__all__ = [
    "get_files_repository",
    "get_projects_repository",
]
