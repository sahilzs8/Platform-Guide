"""
Service for managing beta_recon Python code storage and retrieval.

This service handles:
- Saving Python code to S3
- Creating recon_configurations records for beta_recon
- Retrieving code and explanation from S3
"""
from uuid import uuid4
from typing import Optional, Tuple, Dict, Any
from app.services.s3_service import S3Service
from app.services.logging_service import get_logger
from app.repositories.recon_configurations_repository import ReconConfigurationsRepository

logger = get_logger(__name__)


class BetaReconCodeService:
    """Service for storing and retrieving beta_recon Python code."""

    def __init__(self, s3_service: Optional[S3Service] = None):
        self.s3_service = s3_service or S3Service()
        self.recon_config_repo = ReconConfigurationsRepository()

    def _generate_s3_key(self, recon_id: str, user_id: str, project_id: str) -> str:
        """Generate S3 key for recon code storage."""
        return f"beta_recon/{recon_id}/{user_id}/{project_id}/recon_code.py"

    async def save_recon_code(
        self,
        code: str,
        explanation: str,
        user_id: str,
        project_id: str,
        file_id_1: str,
        file_id_2: str,
        config_name: Optional[str] = None,
        db=None
    ) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Save Python code to S3 and create a new recon_configuration record.

        Each call creates a NEW recon_id (never updates existing).

        Args:
            code: Python code string
            explanation: Brief explanation of the code logic
            user_id: User ID
            project_id: Project ID
            file_id_1: First file ID
            file_id_2: Second file ID
            config_name: Optional name for this configuration
            db: Database session

        Returns:
            Tuple[recon_id, s3_key, error_message] - recon_id and s3_key if successful, error_message if failed
        """
        # Generate new UUID for this configuration
        recon_id = str(uuid4())

        # Generate S3 key
        s3_key = self._generate_s3_key(recon_id, user_id, project_id)

        # Upload code to S3
        if not self.s3_service.upload_content(code, s3_key, content_type="text/x-python"):
            logger.error(f"Failed to upload code to S3 for recon_id: {recon_id}")
            return None, None, "Failed to upload code to S3"

        logger.info(f"Uploaded code to S3: {s3_key}")

        # Generate config name if not provided
        if not config_name:
            config_name = f"Beta Recon - {file_id_1[:8]}_{file_id_2[:8]}"

        # Create DB record with config_data containing S3 key and explanation
        config_data = {
            "id": recon_id,
            "config_name": config_name,
            "config_data": {
                "type": "beta_recon",
                "code_s3_key": s3_key,
                "explanation": explanation
            },
            "sample_file_id_1": file_id_1,
            "sample_file_id_2": file_id_2,
            "status": "draft",
            "created_by": user_id
        }

        try:
            await self.recon_config_repo.create({"data": config_data}, db=db)
            logger.info(f"Created beta_recon configuration: {recon_id}")
            return recon_id, s3_key, None
        except Exception as e:
            logger.error(f"Failed to create recon configuration: {e}")
            return None, None, f"Failed to save configuration: {str(e)}"

    async def get_recon_code(
        self,
        recon_id: str,
        user_id: Optional[str] = None,
        project_id: Optional[str] = None,
        db=None
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Retrieve Python code from S3 along with explanation.

        Args:
            recon_id: Configuration ID
            user_id: Optional user scope (created_by)
            project_id: Optional project scope
            db: Database session

        Returns:
            Tuple[{code, explanation, metadata}, error_message]
        """
        # Fetch configuration from DB
        config = await self.recon_config_repo.find_by_id(
            recon_id,
            db=db,
            created_by=user_id,
            project_id=project_id,
        )

        if not config:
            return None, f"Configuration not found: {recon_id}"

        config_data = config.config_data or {}

        # Check if this is a beta_recon type
        if config_data.get("type") != "beta_recon":
            return None, f"Configuration {recon_id} is not a beta_recon type"

        s3_key = config_data.get("code_s3_key")
        if not s3_key:
            return None, f"No code S3 key found for configuration: {recon_id}"

        # Download code from S3
        code = self.s3_service.download_content(s3_key)

        if code is None:
            return None, f"Failed to download code from S3: {s3_key}"

        return {
            "recon_id": str(config.id),
            "code": code,
            "explanation": config_data.get("explanation", ""),
            "config_name": config.config_name,
            "file_id_1": str(config.sample_file_id_1),
            "file_id_2": str(config.sample_file_id_2),
            "status": config.status,
            "created_at": config.created_at.isoformat() if config.created_at else None,
            "created_by": config.created_by
        }, None
