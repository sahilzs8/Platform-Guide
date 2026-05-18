from typing import TYPE_CHECKING

from .s3_service import S3Service
from .project_service import ProjectService

if TYPE_CHECKING:
    from .recon_service import ReconService

def get_s3_service() -> S3Service:
    """Dependency to get S3Service instance"""
    return S3Service()


def get_header_identifier_runner():
    """Dependency to get HeaderIdentifierRunner instance"""
    from app.agents.header_identifier.main import HeaderIdentifierRunner
    return HeaderIdentifierRunner()


def get_configurations_service():
    """Dependency to get ConfigurationsService instance"""
    from .configurations_service import ConfigurationsService
    from app.repositories.dependencies import get_configurations_repository
    
    configurations_repo = get_configurations_repository()
    return ConfigurationsService(configurations_repo=configurations_repo)


def get_files_service():
    """Dependency to get FilesService instance"""
    # Late import to avoid circular dependency
    from .files_service import FilesService
    from app.repositories.dependencies import get_files_repository
    
    # Manually resolve dependencies
    files_repo = get_files_repository()
    s3_service = get_s3_service()
    header_identifier = get_header_identifier_runner()
    configurations_service = get_configurations_service()
    
    return FilesService(
        files_repo=files_repo, 
        s3_service=s3_service, 
        header_identifier=header_identifier,
        configurations_service=configurations_service
    )


def get_project_service() -> ProjectService:
    """Dependency to get ProjectService instance"""
    from app.repositories.dependencies import get_projects_repository

    projects_repo = get_projects_repository()
    return ProjectService(projects_repo=projects_repo)

# Singleton instance for ReconService
_recon_service_instance = None

def get_recon_service() -> 'ReconService':
    """Dependency to get ReconService instance (singleton)"""
    global _recon_service_instance
    
    if _recon_service_instance is None:
        from app.repositories.dependencies import get_files_repository
        from .recon_service import ReconService
        
        _recon_service_instance = ReconService(
            s3_service=get_s3_service(),
            files_repo=get_files_repository()
        )
        print("Created new ReconService singleton instance")
    else:
        print("Reusing existing ReconService singleton instance")
    
    return _recon_service_instance


# Export for easy importing
__all__ = ["get_s3_service", "get_files_service", "get_header_identifier_runner", "get_configurations_service", "get_project_service", "get_recon_service"] 