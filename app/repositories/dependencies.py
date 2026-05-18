from .files_respoitory import FilesRepository
from .projects_repository import ProjectsRepository
from .configurations_repository import ConfigurationsRepository
from .recon_configurations_repository import ReconConfigurationsRepository
from .reconciliation_job_repository import ReconciliationJobRepository
from .talk_to_data_session_repository import TalkToDataSessionRepository


def get_files_repository() -> FilesRepository:
    """Dependency to get FilesRepository instance"""
    return FilesRepository()


def get_projects_repository() -> ProjectsRepository:
    """Dependency to get ProjectsRepository instance"""
    return ProjectsRepository()

def get_configurations_repository() -> ConfigurationsRepository:
    """Dependency to get ConfigurationsRepository instance"""
    return ConfigurationsRepository()

def get_recon_configurations_repository() -> ReconConfigurationsRepository:
    """Dependency to get ReconConfigurationsRepository instance"""
    return ReconConfigurationsRepository()

def get_reconciliation_jobs_repository() -> ReconciliationJobRepository:
    """Dependency to get ReconciliationJobRepository instance"""
    return ReconciliationJobRepository()

def get_talk_to_data_session_repository() -> TalkToDataSessionRepository:
    """Dependency to get TalkToDataSessionRepository instance"""
    return TalkToDataSessionRepository()


# Export for easy importing
__all__ = [
    "get_files_repository",
    "get_configurations_repository",
    "get_recon_configurations_repository",
    "get_reconciliation_jobs_repository",
    "get_talk_to_data_session_repository",
]
