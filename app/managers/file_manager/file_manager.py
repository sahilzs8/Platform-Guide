from typing import Optional, Dict, Any, List, Tuple
from app.services.logging_service import get_logger
import json
import os
import re
import shutil
import pandas as pd

from app.models.file import File
from app.utils.file_utils import FileUtils
from app.utils.pandas_utils import DataFrameReader
from app.utils.schema_metadata_utils import build_schema_aware_column_metadata
from app.transformer import transform_df_sqlcompatible
from app.utils.transformation_engine import transform_dataframe_with_config
from app.schemas.configurations import DerivedColumnConfig
from app.etl_engine.file_table_extractor import FileTableExtractor
from app.enums.configurations import ConfigurationType
from app.enums.files import FileStatus
from app.schemas.json_query import SQLCompatibleQuery
from app.services.s3_service import S3Service
from app.core.database import get_db

logger = get_logger(__name__)


class FileManager:
    """
    Comprehensive file management class that handles file operations, 
    configurations, and local file lifecycle.
    """
    
    def __init__(
        self,
        file_record: File,
        s3_service: S3Service,
        configurations_repo,
        recon_configurations_repo=None
    ):
        self.file_record = file_record
        self.configurations_repo = configurations_repo
        self.recon_configurations_repo = recon_configurations_repo
        self.s3_service = s3_service
        self.file_utils = FileUtils()
        self.df_reader = DataFrameReader()
        # Local file path properties using FileUtils methods
        self._raw_file_path: Optional[str] = None
        self._sampled_data_path: Optional[str] = None
        self._transformed_sample_data_path: Optional[str] = None
        self._extracted_file_path: Optional[str] = None
        self._with_schema_file_path: Optional[str] = None
        self._transformed_file_path: Optional[str] = None
        # TODO: Implement these properties when sample-level transformations are needed
        # self._sampled_extracted_file_path: Optional[str] = None
        # self._sampled_with_schema_file_path: Optional[str] = None
        # self._sampled_transformed_file_path: Optional[str] = None
        
        # Lazy-loaded configurations
        self._transformation_config: Optional[Dict[str, Any]] = None
        self._file_read_config: Optional[Dict[str, Any]] = None
        self._schema_config: Optional[Dict[str, Any]] = None

        # Lazy-loaded configuration records
        self._transformation_record: Optional[Any] = None
        self._file_read_record: Optional[Any] = None
        self._schema_record: Optional[Any] = None
    
    # === PROPERTY ACCESSORS ===
    
    @property
    def raw_file_path(self) -> str:
        """Get local path for raw file using FileUtils.get_local_file_path"""
        if self._raw_file_path is None:
            logger.info(
                "[FileManager] raw_file_path:resolve_start file_id=%s storage_path=%s",
                self.file_record.id,
                self.file_record.storage_path,
            )
            self._raw_file_path = self.file_utils.get_local_file_path(self.file_record)
            ensured = self._ensure_file_exists_locally(self._raw_file_path, self.file_record.storage_path)
            logger.info(
                "[FileManager] raw_file_path:resolve_done file_id=%s local_path=%s exists=%s ensured=%s",
                self.file_record.id,
                self._raw_file_path,
                os.path.exists(self._raw_file_path),
                ensured,
            )
            if not ensured:
                logger.error(f"Failed to ensure file exists locally: {self._raw_file_path}")
                
        return self._raw_file_path
    
    @property
    def sampled_data_path(self) -> str:
        """Get local path for sampled data using FileUtils.get_local_sampled_data_path"""
        if self._sampled_data_path is None:
            self._sampled_data_path = self.file_utils.get_local_sampled_data_path(self.file_record)
            if self.file_record.sampled_data_path:
                if not self._ensure_file_exists_locally(self._sampled_data_path, self.file_record.sampled_data_path):
                    logger.error(f"Failed to ensure sampled data file exists locally: {self._sampled_data_path}")
            else:
                logger.info("No sampled_data_path in database, skipping S3 download")
                
        return self._sampled_data_path

    @property
    async def extracted_file_path(self) -> Optional[str]:
        """Get local path for extracted file using FileUtils.generate_local_extracted_data_path"""
        if self._extracted_file_path is None:
            self._extracted_file_path = self.file_utils.generate_local_extracted_data_path(self.file_record)

        if not os.path.exists(self._extracted_file_path):
            df, error = await self.extract_table_data(save_to_local=True)
            if df is not None and not df.empty:
                return self._extracted_file_path
            logger.warning(f"Failed to extract data for {self.file_record.id}: {error}")
            return None

        return self._extracted_file_path

    @property
    async def with_schema_file_path(self) -> Optional[str]:
        """Get local path for schema-applied data using FileUtils.generate_local_schema_data_path"""
        if self._with_schema_file_path is None:
            self._with_schema_file_path = self.file_utils.generate_local_schema_data_path(self.file_record)

        if not os.path.exists(self._with_schema_file_path):
            df, error = await self.apply_schema_config()
            if df is not None and not df.empty:
                self._save_dataframe_to_path(df, self._with_schema_file_path)
                return self._with_schema_file_path
            logger.warning(f"Failed to apply schema for {self.file_record.id}: {error}")
            return None

        return self._with_schema_file_path

    @property
    async def transformed_file_path(self) -> Optional[str]:
        """Get local path for transformed data using FileUtils.generate_transformed_data_path"""
        if self._transformed_file_path is None:
            self._transformed_file_path = self.file_utils.generate_transformed_data_path(self.file_record)

        if not os.path.exists(self._transformed_file_path):
            df, error = await self.apply_transformation()
            if df is not None and not df.empty:
                self._save_dataframe_to_path(df, self._transformed_file_path)
                return self._transformed_file_path
            logger.warning(f"Failed to transform data for {self.file_record.id}: {error}")
            return None

        return self._transformed_file_path
    
    @staticmethod
    async def get_raw_file_path_from_file_manager(file_id: str, user_id: str) -> str:
        """
        Get the raw file path using FileManager.
        
        Args:
            file_id: The file identifier
            user_id: The user identifier
            
        Returns:
            str: The local file path for the raw file
            
        Raises:
            ValueError: If file not found or file manager creation fails
        """
        try:
            logger.info(
                "[FileManager] get_raw_file_path_from_file_manager:start file_id=%s user_id=%s",
                file_id,
                user_id,
            )
            # Get files service to access file manager registry
            from app.services.dependencies import get_files_service
            from app.core.database import get_db
            
            files_service = get_files_service()
            
            # Get database session
            async with get_db() as db:
                logger.info(
                    "[FileManager] get_raw_file_path_from_file_manager:request_registry file_id=%s user_id=%s",
                    file_id,
                    user_id,
                )
                # Get file manager from registry
                file_manager = await files_service.file_manager_registry.get_file_manager(
                    user_id=user_id,
                    file_id=file_id,
                    create_if_not_exists=True,
                    db=db
                )
                
                if not file_manager:
                    raise ValueError(f"Failed to get file manager for file_id: {file_id}")
                
                # Return the raw file path (this will ensure file exists locally)
                resolved_path = file_manager.raw_file_path
                logger.info(
                    "[FileManager] get_raw_file_path_from_file_manager:resolved file_id=%s path=%s exists=%s",
                    file_id,
                    resolved_path,
                    os.path.exists(resolved_path),
                )
                return resolved_path
            
        except Exception as e:
            logger.error(f"Error getting raw file path for file_id {file_id}: {str(e)}")
            raise ValueError(f"Failed to get file path: {str(e)}")
    
    @staticmethod
    async def get_extracted_file_path_from_file_manager(file_id: str, user_id: str) -> str:
        """
        Get the extracted CSV path using FileManager, ensuring the extraction pipeline runs if needed.
        
        Args:
            file_id: The file identifier
            user_id: The user identifier
            
        Returns:
            str: The local file path for the extracted CSV
            
        Raises:
            ValueError: If file not found or extraction fails
        """
        try:
            from app.services.dependencies import get_files_service
            from app.core.database import get_db
            
            files_service = get_files_service()
            
            async with get_db() as db:
                file_manager = await files_service.file_manager_registry.get_file_manager(
                    user_id=user_id,
                    file_id=file_id,
                    create_if_not_exists=True,
                    db=db
                )
                
                if not file_manager:
                    raise ValueError(f"Failed to get file manager for file_id: {file_id}")
                
                extracted_path = await file_manager.extracted_file_path
                if not extracted_path:
                    raise ValueError(f"Failed to materialize extracted file for file_id: {file_id}")
                
                return extracted_path
            
        except Exception as e:
            logger.error(f"Error getting extracted file path for file_id {file_id}: {str(e)}")
            raise ValueError(f"Failed to get extracted file path: {str(e)}")

    @staticmethod
    async def get_sampled_data_path_from_file_manager(file_id: str, user_id: str) -> str:
        """
        Get the local sampled-data CSV path using FileManager, ensuring download from S3 when configured.

        Args:
            file_id: The file identifier
            user_id: The user identifier

        Returns:
            str: The local file path for sampled data

        Raises:
            ValueError: If file manager is missing or sampled data is not available locally
        """
        try:
            from app.services.dependencies import get_files_service
            from app.core.database import get_db

            files_service = get_files_service()

            async with get_db() as db:
                logger.info(
                    "[FileManager] get_sampled_data_path_from_file_manager:start file_id=%s user_id=%s",
                    file_id,
                    user_id,
                )
                file_manager = await files_service.file_manager_registry.get_file_manager(
                    user_id=user_id,
                    file_id=file_id,
                    create_if_not_exists=True,
                    db=db,
                )

                if not file_manager:
                    raise ValueError(f"Failed to get file manager for file_id: {file_id}")

                sampled_path = file_manager.sampled_data_path
                if not sampled_path or not os.path.exists(sampled_path):
                    raise ValueError(
                        f"Sampled data not available locally for file_id: {file_id}. "
                        "Ensure schema detection has run and sampled data is present."
                    )

                logger.info(
                    "[FileManager] get_sampled_data_path_from_file_manager:resolved file_id=%s path=%s",
                    file_id,
                    sampled_path,
                )
                return sampled_path

        except ValueError:
            raise
        except Exception as e:
            logger.error(
                "Error getting sampled data path for file_id %s: %s",
                file_id,
                str(e),
            )
            raise ValueError(f"Failed to get sampled data path: {str(e)}")

    @staticmethod
    async def get_transformed_sample_data_path_from_file_manager(
        file_id: str,
        user_id: str,
    ) -> str:
        """
        Local path to the transformed sample CSV (``transformed.csv``), rehydrating from S3
        using ``file_record.sampled_data_path`` when missing and file status allows.

        Raises:
            ValueError: If FileManager is missing or the transformed sample cannot be materialized.
        """
        try:
            from app.services.dependencies import get_files_service
            from app.core.database import get_db

            files_service = get_files_service()

            async with get_db() as db:
                logger.info(
                    "[FileManager] get_transformed_sample_data_path_from_file_manager:start "
                    "file_id=%s user_id=%s",
                    file_id,
                    user_id,
                )
                file_manager = await files_service.file_manager_registry.get_file_manager(
                    user_id=user_id,
                    file_id=file_id,
                    create_if_not_exists=True,
                    db=db,
                )
                if not file_manager:
                    raise ValueError(f"Failed to get file manager for file_id: {file_id}")

                path = file_manager.transformed_sample_data_path
                logger.info(
                    "[FileManager] get_transformed_sample_data_path_from_file_manager:resolved "
                    "file_id=%s path=%s",
                    file_id,
                    path,
                )
                return path

        except FileNotFoundError as e:
            raise ValueError(str(e)) from e
        except ValueError:
            raise
        except Exception as e:
            logger.error(
                "Error getting transformed sample path for file_id %s: %s",
                file_id,
                str(e),
            )
            raise ValueError(f"Failed to get transformed sample data path: {str(e)}") from e

    @property
    def transformed_sample_data_path(self) -> str:
        """
        Get local path for transformed sample data.
        Ensures the sample file exists (created during schema detection).

        Unlike transformed_file_path (async, regenerates on-demand), sample data
        is created once and updated in-place, so we verify existence rather than regenerate.

        Returns:
            str: Path to transformed sample data

        Raises:
            FileNotFoundError: If sample data file doesn't exist (indicates schema detection not run)
        """
        if self._transformed_sample_data_path is None:
            self._transformed_sample_data_path = self.file_utils.generate_transformed_sample_data_path(self.file_record)

        # Ensure transformed sample exists locally; rehydrate from S3 on cache miss.
        if not os.path.exists(self._transformed_sample_data_path):
            can_rehydrate_transformed = self.file_record.status in {
                "schema_detected",
                "data_profiling_completed",
                "transformation_configured",
            }
            if can_rehydrate_transformed and self.file_record.sampled_data_path:
                ensured = self._ensure_file_exists_locally(
                    self._transformed_sample_data_path,
                    self.file_record.sampled_data_path,
                )
                if not ensured:
                    logger.warning(
                        "Failed to ensure transformed sample data exists locally for file %s from key %s",
                        self.file_record.id,
                        self.file_record.sampled_data_path,
                    )
            if not os.path.exists(self._transformed_sample_data_path):
                error_msg = (
                    f"Transformed sample data not found at {self._transformed_sample_data_path}. "
                    f"Run schema detection first to create sample data."
                )
                logger.error(error_msg)
                raise FileNotFoundError(error_msg)

        return self._transformed_sample_data_path

    async def normalize_schema_transformation_config(
        self,
        schema_config: Optional[Dict[str, Any]] = None,
        db=None,
    ) -> Optional[Dict[str, Any]]:
        """
        Normalize persisted schema payloads into the flat transformation-engine shape.

        Stored schema configs may be either:
        - {"columns": [...]}
        - {"transformation_config": {"columns": [...]}, "explanation": ..., ...}
        """
        config_to_use = schema_config
        if config_to_use is None:
            config_to_use = await self._load_schema_config(db)

        if not config_to_use:
            return None

        if isinstance(config_to_use, str):
            try:
                config_to_use = json.loads(config_to_use)
            except json.JSONDecodeError:
                logger.error("Failed to parse schema config JSON for file %s", self.file_record.id)
                return None

        if not isinstance(config_to_use, dict):
            logger.error("Schema config for file %s is not a dict: %s", self.file_record.id, type(config_to_use))
            return None

        if isinstance(config_to_use.get("columns"), list):
            return {"columns": config_to_use["columns"]}

        transformation_config = config_to_use.get("transformation_config")
        if isinstance(transformation_config, dict) and isinstance(transformation_config.get("columns"), list):
            return {"columns": transformation_config["columns"]}

        logger.warning(
            "Schema config for file %s did not contain columns. Keys=%s",
            self.file_record.id,
            list(config_to_use.keys()),
        )
        return None

    def _normalize_sqlcompatible_query(
        self,
        transformation_config: Optional[Dict[str, Any]],
    ) -> Optional[SQLCompatibleQuery]:
        if not transformation_config:
            return None

        if isinstance(transformation_config, SQLCompatibleQuery):
            return transformation_config

        return SQLCompatibleQuery(**transformation_config)

    def _invalidate_materialized_artifacts(
        self,
        *,
        include_extracted: bool = False,
        include_schema: bool = True,
        include_transformed: bool = True,
        include_preview: bool = False,
    ) -> None:
        paths_to_remove: List[str] = []

        if include_extracted:
            paths_to_remove.append(self.file_utils.generate_local_extracted_data_path(self.file_record))
            self._extracted_file_path = None

        if include_schema:
            paths_to_remove.append(self.file_utils.generate_local_schema_data_path(self.file_record))
            self._with_schema_file_path = None

        if include_transformed:
            paths_to_remove.append(self.file_utils.generate_transformed_data_path(self.file_record))
            self._transformed_file_path = None

        if include_preview:
            paths_to_remove.append(self.file_utils.generate_transformed_sample_data_path(self.file_record))
            self._transformed_sample_data_path = None

        for path in paths_to_remove:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception as exc:
                logger.warning("Failed to invalidate cached artifact %s: %s", path, exc)

    async def materialize_schema_artifacts(
        self,
        schema_response: Dict[str, Any],
        db,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Persist schema config and rebuild all schema-derived artifacts through FileManager.
        """
        try:
            _, save_error = await self.save_schema_config(config_data=schema_response, db=db)
            if save_error:
                return None, save_error

            schema_df, schema_error = await self.apply_schema_config(schema_response, db=db)
            if schema_error:
                return None, schema_error
            if schema_df is None or schema_df.empty:
                return None, "Schema application returned no data"

            schema_path = self.file_utils.generate_local_schema_data_path(self.file_record)
            self._save_dataframe_to_path(schema_df, schema_path)
            self._with_schema_file_path = schema_path

            preview_path = self.file_utils.generate_transformed_sample_data_path(self.file_record)
            self._save_dataframe_to_path(schema_df, preview_path)
            self._transformed_sample_data_path = preview_path

            transformed_s3_key = f"{self.file_record.storage_path.rsplit('.', 1)[0]}_transformed_sample.csv"
            if not self.s3_service.upload_file_with_retry(
                preview_path,
                transformed_s3_key,
                max_retries=3,
                retry_delay_seconds=1.0,
            ):
                return None, "Failed to upload transformed sample data to S3 after retries"

            from app.repositories.dependencies import get_files_repository

            files_repo = get_files_repository()
            update_result = await files_repo.update(
                {
                    "data": {
                        "status": FileStatus.SCHEMA_DETECTED.value,
                        "sampled_data_path": transformed_s3_key,
                    },
                    "options": {"where": {"id": self.file_record.id}},
                },
                db=db,
            )
            if not update_result:
                return None, "Failed to update file record with schema artifacts"

            self.file_record.status = FileStatus.SCHEMA_DETECTED.value
            self.file_record.sampled_data_path = transformed_s3_key

            return {
                "schema_path": schema_path,
                "preview_path": preview_path,
                "preview_s3_key": transformed_s3_key,
            }, None
        except Exception as exc:
            logger.error("Failed to materialize schema artifacts for file %s: %s", self.file_record.id, exc, exc_info=True)
            return None, f"Failed to materialize schema artifacts: {str(exc)}"
    
    async def save_beta_recon_config(
        self,
        code: str,
        explanation: str,
        partner_file_id: str,
        project_id: Optional[str] = None,
        config_name: Optional[str] = None,
        db=None
    ) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Save beta recon Python code to S3 and create a recon_configuration record.
        Delegates to BetaReconCodeService.
        
        Args:
            code: Python code string
            explanation: Brief explanation of the code logic
            partner_file_id: The ID of the second file in reconciliation
            project_id: Project ID (optional)
            config_name: Optional name for this configuration
            db: Database session
            
        Returns:
            Tuple[recon_id, s3_key, error_message]
        """
        from app.services.beta_recon_code_service import BetaReconCodeService
        
        try:
            code_service = BetaReconCodeService(s3_service=self.s3_service)
            # Ensure the recon_config_repo is passed if we have it
            if self.recon_configurations_repo:
                code_service.recon_config_repo = self.recon_configurations_repo
                
            recon_id, s3_key, error = await code_service.save_recon_code(
                code=code,
                explanation=explanation,
                user_id=self.file_record.user_id,
                project_id=project_id or self.file_record.project_id or "default",
                file_id_1=str(self.file_record.id),
                file_id_2=str(partner_file_id),
                config_name=config_name,
                db=db
            )
            return recon_id, s3_key, error
        except Exception as e:
            logger.error(f"Failed to save beta recon config via FileManager: {e}")
            return None, None, str(e)

    async def save_file_read_config(self, config_data: Dict[str, Any], db) -> Tuple[Optional[str], Optional[str]]:
        """Save file read configuration for this file."""
        from uuid import uuid4
        try:
            config_id = str(uuid4())
            config_entry = {
                "id": config_id,
                "file_id": self.file_record.id,
                "config_type": ConfigurationType.FILE_READ_CONFIG.value,
                "config_data": config_data
            }
            await self.configurations_repo.create({"data": config_entry}, db=db)
            self._file_read_config = config_data
            return config_id, None
        except Exception as e:
            logger.error(f"Failed to save file read config via FileManager: {e}")
            return None, str(e)

    async def save_schema_config(self, config_data: Dict[str, Any], db) -> Tuple[Optional[str], Optional[str]]:
        """Save schema configuration for this file."""
        from uuid import uuid4
        try:
            config_id = str(uuid4())
            config_entry = {
                "id": config_id,
                "file_id": self.file_record.id,
                "config_type": ConfigurationType.SCHEMA_CONFIG.value,
                "config_data": config_data
            }
            await self.configurations_repo.create({"data": config_entry}, db=db)
            self._schema_config = config_data
            self._invalidate_materialized_artifacts(include_schema=True, include_transformed=True, include_preview=True)
            return config_id, None
        except Exception as e:
            logger.error(f"Failed to save schema config via FileManager: {e}")
            return None, str(e)

    async def save_transformation_config(self, config_data: Dict[str, Any], db) -> Tuple[Optional[str], Optional[str]]:
        """Save transformation configuration for this file."""
        from uuid import uuid4
        try:
            config_id = str(uuid4())
            config_entry = {
                "id": config_id,
                "file_id": self.file_record.id,
                "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value,
                "config_data": config_data
            }
            await self.configurations_repo.create({"data": config_entry}, db=db)
            self._transformation_config = config_data
            self._invalidate_materialized_artifacts(include_schema=False, include_transformed=True, include_preview=False)
            return config_id, None
        except Exception as e:
            logger.error(f"Failed to save transformation config via FileManager: {e}")
            return None, str(e)

    async def save_data_profile_config(self, config_data: Dict[str, Any], db) -> Tuple[Optional[str], Optional[str]]:
        """Save data profile configuration for this file."""
        from uuid import uuid4
        try:
            config_id = str(uuid4())
            config_entry = {
                "id": config_id,
                "file_id": self.file_record.id,
                "config_type": ConfigurationType.DATA_PROFILE_CONFIG.value,
                "config_data": config_data
            }
            await self.configurations_repo.create({"data": config_entry}, db=db)
            return config_id, None
        except Exception as e:
            logger.error(f"Failed to save data profile config via FileManager: {e}")
            return None, str(e)

    async def add_derived_column_sql_config(self, sql_config: dict, db) -> Tuple[Optional[str], Optional[str]]:
        """
        Add a derived column SQL configuration to the transformation config.
        Updates existing config or creates new one.
        """
        from uuid import uuid4
        try:
            # Load existing config or initialize new one
            config_data = await self._load_transformation_config(db) or {}
            
            if "derived_columns" not in config_data:
                config_data["derived_columns"] = []

            column_name = sql_config.get("column_name")
            # Remove existing if present
            config_data["derived_columns"] = [
                c for c in config_data["derived_columns"]
                if c.get("column_name") != column_name
            ]
            
            config_data["derived_columns"].append({
                "sql_query": sql_config.get("sql_query"),
                "column_name": column_name,
                "column_type": sql_config.get("column_type")
            })

            # Check if record exists in DB to decide between update or create
            existing_record = await self.configurations_repo.find_one({
                "options": {
                    "where": {
                        "file_id": self.file_record.id,
                        "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value
                    }
                }
            }, db=db)

            if existing_record:
                await self.configurations_repo.update({
                    "data": {"config_data": config_data},
                    "options": {"where": {"id": existing_record.id}}
                })
                self._transformation_config = config_data
                self._invalidate_materialized_artifacts(include_schema=False, include_transformed=True, include_preview=False)
                return existing_record.id, None
            else:
                return await self.save_transformation_config(config_data, db)
                
        except Exception as e:
            logger.error(f"Failed to add derived column SQL config via FileManager: {e}")
            return None, str(e)

    async def add_derived_column_config(self, column_config: Any, db) -> Tuple[Optional[str], Optional[str]]:
        """
        Add a derived column configuration (Pydantic model) to the transformation config.
        """
        from uuid import uuid4
        try:
            column_config_json = column_config.model_dump(exclude_none=True, by_alias=True)
            config_data = await self._load_transformation_config(db) or {}
            
            if "columns" not in config_data:
                config_data["columns"] = column_config_json["columns"]
            else:
                new_aliases = [c["alias"] for c in column_config_json["columns"] if "alias" in c]
                # Merge: Keep existing columns that aren't being updated
                merged_columns = [
                    c for c in config_data["columns"]
                    if c.get("alias") not in new_aliases
                ]
                merged_columns.extend(column_config_json["columns"])
                config_data["columns"] = merged_columns

            # Check if record exists in DB
            existing_record = await self.configurations_repo.find_one({
                "options": {
                    "where": {
                        "file_id": self.file_record.id,
                        "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value
                    }
                }
            }, db=db)

            if existing_record:
                await self.configurations_repo.update({
                    "data": {"config_data": config_data},
                    "options": {"where": {"id": existing_record.id}}
                })
                self._transformation_config = config_data
                self._invalidate_materialized_artifacts(include_schema=False, include_transformed=True, include_preview=False)
                return existing_record.id, None
            else:
                return await self.save_transformation_config(config_data, db)

        except Exception as e:
            logger.error(f"Failed to add derived column config via FileManager: {e}")
            return None, str(e)

    # === CONFIGURATION RETRIEVAL ===

    async def get_file_read_config(self, db=None) -> Optional[Dict[str, Any]]:
        """Get file read configuration data."""
        return await self._load_file_read_config(db)

    async def get_file_read_record(self, db=None) -> Optional[Any]:
        """Get full file read configuration record."""
        if self._file_read_record is None:
            await self._load_file_read_config(db)
        return self._file_read_record

    async def get_schema_config(self, db=None) -> Optional[Dict[str, Any]]:
        """Get schema configuration data."""
        return await self._load_schema_config(db)

    async def get_schema_record(self, db=None) -> Optional[Any]:
        """Get full schema configuration record."""
        if self._schema_record is None:
            await self._load_schema_config(db)
        return self._schema_record

    @staticmethod
    def schema_aware_metadata(
        df: pd.DataFrame,
        schema_config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Dict[str, Any]]:
        """
        Per-column stats (counts, sample values) merged with schema-agent column types when available.

        Use when you already have ``schema_config`` (e.g. from ``get_schema_config``). For automatic
        DB load, use ``build_schema_aware_metadata``.
        """
        return build_schema_aware_column_metadata(df, schema_config)

    async def build_schema_aware_metadata(
        self,
        df: pd.DataFrame,
        schema_config: Optional[Dict[str, Any]] = None,
        db=None,
    ) -> Dict[str, Dict[str, Any]]:
        """
        Same as ``schema_aware_metadata``, but loads schema from the database when ``schema_config`` is omitted.
        """
        cfg = schema_config
        if cfg is None:
            cfg = await self._load_schema_config(db)
        return build_schema_aware_column_metadata(df, cfg)

    async def get_transformation_config(self, db=None) -> Optional[Dict[str, Any]]:
        """Get transformation configuration data."""
        return await self._load_transformation_config(db)

    async def get_transformation_record(self, db=None) -> Optional[Any]:
        """Get full transformation configuration record."""
        if self._transformation_record is None:
            await self._load_transformation_config(db)
        return self._transformation_record

    # === CONFIGURATION LAZY LOADING ===
    
    async def _load_transformation_config(self, db=None) -> Optional[Dict[str, Any]]:
        """
        Lazy load transformation configuration from database (stored as original format).
        
        Args:
            db: Database session for configuration retrieval
            
        Returns:
            Original transformation configuration data or None if not found
        """
        # TODO: Re-enable caching once all config updates use FileManager
        if False:
            return self._transformation_config

        if db is None:
            if not self.configurations_repo:
                logger.warning("Cannot load transformation config: missing configurations_repo")
                return None
            async with get_db() as session:
                return await self._load_transformation_config(session)
            
        try:
            config = await self.configurations_repo.find_config_by_file_id_and_type({
                "file_id": self.file_record.id,
                "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value
            }, db=db)

            if config and config.config_data:
                # Store the original config format (don't convert here)
                self._transformation_record = config
                self._transformation_config = config.config_data
                logger.info(f"Loaded transformation config for file {self.file_record.id}")
                return self._transformation_config
            
            logger.info(f"No transformation config found for file {self.file_record.id}")
            return None
            
        except Exception as e:
            logger.error(f"Failed to load transformation config: {e}")
            return None
    
    async def _load_file_read_config(self, db=None) -> Optional[Dict[str, Any]]:
        """
        Lazy load file read configuration from database (stored as original format).
        
        Args:
            db: Database session for configuration retrieval
            
        Returns:
            Original file read configuration data or None if not found
        """
        # TODO: Re-enable caching once all config updates use FileManager
        if False:
            return self._file_read_config

        if db is None:
            if not self.configurations_repo:
                logger.warning("Cannot load file read config: missing configurations_repo")
                return None
            async with get_db() as session:
                return await self._load_file_read_config(session)
            
        try:
            config = await self.configurations_repo.find_config_by_file_id_and_type({
                "file_id": self.file_record.id,
                "config_type": ConfigurationType.FILE_READ_CONFIG.value
            }, db=db)
            
            if config and config.config_data:
                # Store the original config format (don't convert here)
                self._file_read_record = config
                self._file_read_config = config.config_data
                logger.info(f"Loaded file read config for file {self.file_record.id}")
                return self._file_read_config
            
            logger.info(f"No file read config found for file {self.file_record.id}")
            return None
            
        except Exception as e:
            logger.error(f"Failed to load file read config: {e}")
            return None

    async def _load_schema_config(self, db=None) -> Optional[Dict[str, Any]]:
        """
        Lazy load schema configuration from database (stored as original format).
        
        Args:
            db: Database session for configuration retrieval
            
        Returns:
            Original schema configuration data or None if not found
        """
        # TODO: Re-enable caching once all config updates use FileManager
        if False:
            return self._schema_config

        if db is None:
            if not self.configurations_repo:
                logger.warning("Cannot load schema config: missing configurations_repo")
                return None
            async with get_db() as session:
                return await self._load_schema_config(session)

        try:
            config = await self.configurations_repo.find_config_by_file_id_and_type({
                "file_id": self.file_record.id,
                "config_type": ConfigurationType.SCHEMA_CONFIG.value
            }, db=db)
            
            if config and config.config_data:
                self._schema_record = config
                self._schema_config = config.config_data
                logger.info(f"Loaded schema config for file {self.file_record.id}")
                return self._schema_config
            
            logger.info(f"No schema config found for file {self.file_record.id}")
            return None
            
        except Exception as e:
            logger.error(f"Failed to load schema config: {e}")
            return None

    def _ensure_parent_directory(self, file_path: str) -> None:
        """Ensure the parent directory for a file path exists."""
        parent_dir = os.path.dirname(file_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

    def _save_dataframe_to_path(self, df: pd.DataFrame, file_path: str) -> None:
        """Persist a dataframe to disk, ensuring directories exist first."""
        self._ensure_parent_directory(file_path)
        self.df_reader.save(df, file_path, index=False)

    @staticmethod
    def _looks_like_local_filesystem_path(path: str) -> bool:
        """Detect legacy local paths mistakenly stored where S3 keys are expected."""
        normalized = path.strip()
        if not normalized:
            return False

        normalized = normalized.replace("\\", "/")
        if os.path.isabs(path):
            return True

        if re.match(r"^[A-Za-z]:[/\\]", path):
            return True

        return normalized.startswith(
            ("tmp/", "./tmp/", "../tmp/", "app/tmp/", "./app/tmp/", "../app/tmp/")
        )

    def _ensure_file_exists_locally(self, local_path: str, s3_key: Optional[str]) -> bool:
        """
        Ensure file exists locally by downloading from S3 if needed.
        """
        if os.path.exists(local_path):
            return True

        if not s3_key:
            return False

        if self._looks_like_local_filesystem_path(s3_key):
            if os.path.exists(s3_key):
                if os.path.abspath(s3_key) != os.path.abspath(local_path):
                    try:
                        self._ensure_parent_directory(local_path)
                        shutil.copy2(s3_key, local_path)
                        logger.info(
                            f"Copied legacy local sampled_data_path to expected path: {s3_key} -> {local_path}"
                        )
                    except Exception as copy_error:
                        logger.error(
                            f"Failed to copy legacy local sampled_data_path from {s3_key} to {local_path}: {copy_error}"
                        )
                        return False
                return True

            logger.warning(
                f"Skipping S3 download because sampled_data_path looks like a local path and is missing: {s3_key}"
            )
            return False

        if not self.s3_service:
            logger.warning("No S3 service available, cannot ensure file exists locally")
            return False

        try:
            return self.s3_service.ensure_file_exists_locally(local_path, s3_key)
        except Exception as e:
            logger.error(f"Error ensuring file exists locally: {e}")
            return False
 
    async def read_file_with_config(self, file_read_config: Optional[Dict[str, Any]] = None, db = None) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
        """
        Read file using FileTableExtractor with configuration.
        
        Args:
            file_read_config: File read configuration containing table extraction rules (optional)
            db: Database session for configuration retrieval (required if file_read_config not provided)
            
        Returns:
            Tuple[Optional[pd.DataFrame], Optional[str]]: (DataFrame, error_message)
        """
        return await self.extract_table_data(file_read_config=file_read_config, db=db, save_to_local=True)

    async def extract_table_data(
        self,
        file_read_config: Optional[Dict[str, Any]] = None,
        db = None,
        save_to_local: bool = False
    ) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
        """
        Core implementation for reading a file using FileTableExtractor with configuration.
        
        Args:
            file_read_config: File read configuration containing table extraction rules (optional)
            db: Database session for configuration retrieval (lazy-loaded if not provided)
            save_to_local: Whether to persist the extracted dataframe to the tmp directory
            
        Returns:
            Tuple[Optional[pd.DataFrame], Optional[str]]: (DataFrame, error_message)
        """
        try:
            config_from_db = False
            config_to_use = file_read_config

            if config_to_use is None:
                # TODO: Re-enable caching once all config updates use FileManager
                if False:
                    config_to_use = self._file_read_config
                else:
                    config_data = await self._load_file_read_config(db)
                    if not config_data:
                        return None, "No file read configuration found in database"
                    config_to_use = config_data
                config_from_db = True
                logger.info(f"Using lazy-loaded file read config for file {self.file_record.id}")
            else:
                logger.info(f"Using provided file read config for file {self.file_record.id}")

            if 'file_read_configuration' not in config_to_use:
                return None, "Invalid file read configuration: missing 'file_read_configuration' key"
            
            extractor = FileTableExtractor(
                file_path=self.raw_file_path, 
                config=config_to_use['file_read_configuration']
            )
            extracted_tables = extractor.extract_all_tables()
            
            if not extracted_tables:
                return None, "No tables extracted from file"
            
            df = pd.DataFrame(list(extracted_tables.values())[0])
            unnamed_columns = [col for col in df.columns if str(col).lower().startswith("unnamed_")]
            if unnamed_columns:
                logger.info(f"Removing UNNAMED_ columns before saving extracted data: {unnamed_columns}")
                df = df.drop(columns=unnamed_columns)

            if save_to_local or config_from_db:
                tmp_file_path = self.file_utils.generate_local_extracted_data_path(self.file_record)
                self._save_dataframe_to_path(df, tmp_file_path)
                logger.info(f"✅ EXTRACTED DATA SAVED TO TMP: {tmp_file_path} (rows: {len(df)}, cols: {len(df.columns)})")
                self._extracted_file_path = tmp_file_path

            logger.info(f"Successfully read file using FileTableExtractor. Shape: {df.shape}")
            return df, None
            
        except Exception as e:
            logger.error(f"Failed to read file with config: {e}")
            return None, f"Failed to read file: {str(e)}"

    async def apply_schema_config(self, schema_config: Optional[Dict[str, Any]] = None, db = None) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
        """
        Apply schema configuration to the extracted data and return the transformed dataframe.
        """
        try:
            config_to_use = await self.normalize_schema_transformation_config(schema_config=schema_config, db=db)
            if not config_to_use:
                return None, "No schema configuration found in database"

            extracted_path = await self.extracted_file_path
            if not extracted_path or not os.path.exists(extracted_path):
                return None, f"Extracted data file not found at {extracted_path}"

            df = self.df_reader.read(extracted_path)
            if df.empty:
                return None, "File is empty, cannot apply Schema configuration"

            df_normalized = self._normalize_dataframe_headers(df)
            transformed_df = transform_dataframe_with_config(df_normalized, config_to_use)

            if transformed_df is None or transformed_df.empty:
                return None, "Failed to transform file - no data returned from transformation engine"

            logger.info(f"Schema transformation completed for file {self.file_record.id}. Shape: {transformed_df.shape}")
            return transformed_df, None

        except Exception as e:
            logger.error(f"Error transforming file with schema config: {str(e)}")
            return None, f"Error transforming file with schema config: {str(e)}"

    async def apply_transformation(
        self,
        derived_column_config: Optional[DerivedColumnConfig] = None,
        db = None
    ) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
        """
        Apply derived column transformations to the full dataset (schema-applied or extracted data).
        """
        try:
            config_to_use = derived_column_config
            if config_to_use is None:
                # TODO: Re-enable caching once all config updates use FileManager
                if False:
                    config_to_use = self._transformation_config
                else:
                    config_data = await self._load_transformation_config(db)
                    if not config_data:
                        return None, "No transformation configuration found in database"
                    config_to_use = config_data
                logger.info(f"Using lazy-loaded transformation config for file {self.file_record.id}")
            else:
                logger.info(f"Using provided transformation config for file {self.file_record.id}")

            try:
                config_to_use = self._normalize_sqlcompatible_query(config_to_use)
            except Exception as conversion_error:
                logger.error(f"Failed to convert config to SQLCompatibleQuery: {conversion_error}")
                return None, f"Invalid configuration format: {str(conversion_error)}"

            schema_path = await self.with_schema_file_path
            source_path = schema_path
            if not source_path or not os.path.exists(source_path):
                source_path = await self.extracted_file_path

            if not source_path or not os.path.exists(source_path):
                return None, "Source data file not found for transformation"

            current_df = self.df_reader.read(source_path)
            if current_df.empty:
                return None, "Source data file is empty, cannot apply transformation"

            updated_df = transform_df_sqlcompatible(current_df.copy(), config_to_use)
            if updated_df is None:
                return None, "Failed to apply derived column transformation - no updated DataFrame returned"

            for target_column in updated_df.columns:
                current_df[target_column] = updated_df[target_column]
                logger.info(f"Applied transformation for column '{target_column}' to file {self.file_record.id}")

            return current_df, None

        except Exception as e:
            logger.error(f"Error applying full-data transformation: {str(e)}")
            return None, f"Error applying transformation: {str(e)}"

    async def apply_transformation_sample(self, derived_column_config: Optional[DerivedColumnConfig] = None, db = None) -> Tuple[bool, Optional[str]]:
        """
        Apply a derived column transformation to the existing transformed sample data.
        This adds the new column without re-applying all previous transformations.
        
        Args:
            derived_column_config: The new derived column configuration to apply (optional)
            db: Database session for configuration retrieval (required if derived_column_config not provided)
            
        Returns:
            Tuple[bool, Optional[str]]: (success, error_message)
        """
        try:
            if not os.path.exists(self.transformed_sample_data_path):
                return False, f"Transformed sample data file not found at {self.transformed_sample_data_path}"         
           
            # Determine which configuration to use
            if derived_column_config is None:
                # No config provided - lazy load from database
                if not db:
                    return False, "Database session required when no derived_column_config is provided"
                
                # Lazy load transformation configuration (stored as original format)
                config_data = await self._load_transformation_config(db)
                if not config_data:
                    return False, "No transformation configuration found in database"
                
                # Use the loaded configuration (will convert to SQLCompatibleQuery below)
                derived_column_config = config_data
                logger.info(f"Using lazy-loaded transformation config for file {self.file_record.id}")
            else:
                # Config provided - will convert to SQLCompatibleQuery below if needed
                logger.info(f"Using provided transformation config for file {self.file_record.id}")

            try:
                derived_column_config = self._normalize_sqlcompatible_query(derived_column_config)
            except Exception as conversion_error:
                logger.error(f"Failed to convert config to SQLCompatibleQuery: {conversion_error}")
                return False, f"Invalid configuration format: {str(conversion_error)}"

            # Read current transformed data
            current_df = self.df_reader.read(self.transformed_sample_data_path)
            
            # Apply transformation to get new columns
            updated_df = transform_df_sqlcompatible(current_df, derived_column_config)
            if updated_df is None:
                return False, "Failed to apply derived column transformation - no updated DataFrame returned"
            
            # Add new columns to existing dataframe
            for target_column in updated_df.columns:
                current_df[target_column] = updated_df[target_column]
                logger.info(f"Applied transformation for column '{target_column}' to file {self.file_record.id}")

            # Save updated dataframe
            self.df_reader.save(current_df, self.transformed_sample_data_path, index=False)
            return True, None
            
        except Exception as e:
            logger.error(f"Error applying transformation: {str(e)}")
            return False, f"Error applying transformation: {str(e)}"

    async def apply_sql_transformation(self, sql_config: dict, db=None) -> Tuple[bool, Optional[str]]:
        """
        Apply a derived column SQL transformation to the existing transformed sample data.
        Executes SQL directly with DuckDB instead of using JsonEngine.

        Args:
            sql_config: Dictionary with sql_query, column_name, column_type
            db: Database session (optional)

        Returns:
            Tuple[bool, Optional[str]]: (success, error_message)
        """
        try:
            if not os.path.exists(self.transformed_sample_data_path):
                return False, f"Transformed sample data file not found at {self.transformed_sample_data_path}"

            import duckdb

            sql_query = sql_config.get("sql_query")
            column_name = sql_config.get("column_name")

            if not sql_query or not column_name:
                return False, "Missing sql_query or column_name in config"

            # Read current transformed data
            current_df = self.df_reader.read(self.transformed_sample_data_path)

            # Execute SQL to get the derived column
            conn = duckdb.connect()
            try:
                conn.register('table_name', current_df)
                result_df = conn.execute(sql_query).fetchdf()

                # Add the new column to the existing dataframe
                if column_name in result_df.columns:
                    current_df[column_name] = result_df[column_name]
                    logger.info(f"Applied SQL transformation for column '{column_name}' to file {self.file_record.id}")
                elif len(result_df.columns) == 1:
                    # If the result has only one column, use that
                    current_df[column_name] = result_df.iloc[:, 0]
                    logger.info(f"Applied SQL transformation for column '{column_name}' (single column result) to file {self.file_record.id}")
                else:
                    return False, f"Column '{column_name}' not found in SQL result. Result columns: {list(result_df.columns)}"

            finally:
                conn.close()

            # Save updated dataframe
            self.df_reader.save(current_df, self.transformed_sample_data_path, index=False)
            return True, None

        except Exception as e:
            logger.error(f"Error applying SQL transformation: {str(e)}")
            return False, f"Error applying SQL transformation: {str(e)}"

    def get_sample_data(self, columns: List[str] = None, max_rows: int = 50) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Read sample data from the sample data location and return requested rows.
        
        Args:
            columns: List of columns to include (if None, include all columns)
            max_rows: Maximum number of rows to return (default 50)
            
        Returns:
            Tuple[Optional[Dict[str, Any]], Optional[str]]: (sample_data_dict, error_message)
        """
        try:
            # Determine which sample data file to read (prefer transformed over regular)
            sample_file_path = None

            try:
                transformed_path = self.transformed_sample_data_path
                if os.path.exists(transformed_path):
                    sample_file_path = transformed_path
                    logger.info(f"Using transformed sample data: {sample_file_path}")
            except FileNotFoundError:
                logger.info(
                    "Transformed sample data unavailable for file %s, falling back to sampled data",
                    self.file_record.id,
                )

            if sample_file_path is None:
                sampled_path = self.sampled_data_path
                if os.path.exists(sampled_path):
                    sample_file_path = sampled_path
                    logger.info(f"Using sampled data: {sample_file_path}")

            if sample_file_path is None:
                return None, f"No sample data file found for file {self.file_record.id}"
            
            # Read and validate data
            df = self.df_reader.read(sample_file_path)
            if df.empty:
                return None, "Sample data file is empty"
            
            # Limit rows to requested amount (capped at dataframe length)
            actual_rows = min(max_rows, len(df))
            df_sample = df.head(actual_rows)
            
            # Filter to requested columns if specified
            if columns:
                available_columns = [col for col in columns if col in df_sample.columns]
                if available_columns:
                    df_sample = df_sample[available_columns]
                    logger.info(f"Filtered to requested columns: {available_columns}")
                else:
                    logger.warning(f"None of the requested columns {columns} found. Available: {list(df_sample.columns)}")
            
            # Clean up columns
            unnamed_columns = [col for col in df_sample.columns if str(col).lower().startswith('unnamed_')]
            if unnamed_columns:
                df_sample = df_sample.drop(columns=unnamed_columns)
                logger.info(f"Removed UNNAMED_ columns: {unnamed_columns}")
            
            # Normalize headers and convert to JSON format
            df_sample = self._normalize_dataframe_headers(df_sample)
            
            sample_data = {
                "columns": list(df_sample.columns),
                "rows": df_sample.to_dict('records'),
                "total_rows": len(df),
                "sample_size": actual_rows,
                "requested_rows": max_rows
            }
            
            logger.info(f"Successfully read sample data: {actual_rows} rows from {len(df)} total rows")
            return sample_data, None
            
        except Exception as e:
            logger.error(f"Error reading sample data: {str(e)}")
            return None, f"Failed to read sample data: {str(e)}"
    
    def _normalize_dataframe_headers(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Normalize DataFrame headers to lowercase with underscores and no special characters.

        Args:
            df: Input DataFrame

        Returns:
            DataFrame with normalized headers
        """
        if df.empty:
            return df

        logger.info(f"Original DataFrame columns: {list(df.columns)}")

        # Create header mapping for normalization
        header_mapping = {}
        for col in df.columns:
            if col and isinstance(col, str):
                # Convert to lowercase, replace spaces and special characters with underscores
                normalized_col = col.lower().replace(' ', '_').replace('-', '_')
                # Remove all special characters except underscores
                normalized_col = re.sub(r'[^a-z0-9_]', '', normalized_col)
                # Remove multiple consecutive underscores
                normalized_col = re.sub(r'_+', '_', normalized_col)
                # Remove leading/trailing underscores
                normalized_col = normalized_col.strip('_')

                if normalized_col and normalized_col != col:
                    header_mapping[col] = normalized_col
                    logger.info(f"Header mapping: '{col}' -> '{normalized_col}'")

        # Apply header normalization if any changes were made
        if header_mapping:
            df = df.rename(columns=header_mapping)
            logger.info(f"Headers normalized. New columns: {list(df.columns)}")
        else:
            logger.info("No header normalization needed - headers are already clean")

        return df

    def get_preview_data(self, max_rows: int = 50) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Get preview data with full file priority order.

        Priority order:
        1. transformed.csv - If derived columns exist
        2. sampled.csv - If schema detected
        3. extracted.csv - If header detected
        4. original file - Fallback

        Args:
            max_rows: Maximum number of rows to return (default 50)

        Returns:
            Tuple[Optional[Dict[str, Any]], Optional[str]]: (preview_data_dict, error_message)
            preview_data_dict contains: columns, rows, total_rows, sample_size, file_type, file_path
        """
        try:
            # Priority 1: transformed sample data
            transformed_path = self.file_utils.generate_transformed_sample_data_path(self.file_record)
            if os.path.exists(transformed_path):
                return self._read_and_format_preview(transformed_path, max_rows, "Transformed Data (with derived columns)")

            # Priority 2: sampled data (schema applied)
            sampled_path = self.file_utils.get_local_sampled_data_path(self.file_record)
            # Also check if we need to download from S3
            if self.file_record.sampled_data_path:
                self._ensure_file_exists_locally(sampled_path, self.file_record.sampled_data_path)
            if os.path.exists(sampled_path):
                return self._read_and_format_preview(sampled_path, max_rows, "Schema Applied Data")

            # Priority 3: extracted data (header identified)
            extracted_path = self.file_utils.generate_local_extracted_data_path(self.file_record)
            if os.path.exists(extracted_path):
                return self._read_and_format_preview(extracted_path, max_rows, "Extracted Data (headers identified)")

            # Priority 4: original file (fallback)
            original_path = self.file_utils.get_local_file_path(self.file_record)
            # Ensure original file exists locally (download from S3 if needed)
            self._ensure_file_exists_locally(original_path, self.file_record.storage_path)
            if os.path.exists(original_path):
                return self._read_and_format_preview(original_path, max_rows, "Original File")

            return None, "No file available for preview"

        except Exception as e:
            logger.error(f"Error getting preview data: {str(e)}")
            return None, f"Failed to get preview data: {str(e)}"

    def _read_and_format_preview(self, file_path: str, max_rows: int, file_type: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Read file and format for preview response.

        Args:
            file_path: Path to the file to read
            max_rows: Maximum rows to return
            file_type: Description of the file type for display

        Returns:
            Tuple[Optional[Dict[str, Any]], Optional[str]]: (preview_data, error_message)
        """
        try:
            df = self.df_reader.read(file_path)
            if df.empty:
                return None, f"File is empty: {file_path}"

            # Get total rows before limiting
            total_rows = len(df)

            # Limit rows
            actual_rows = min(max_rows, total_rows)
            df_sample = df.head(actual_rows)

            # Clean up unnamed columns
            unnamed_columns = [col for col in df_sample.columns if str(col).lower().startswith('unnamed_')]
            if unnamed_columns:
                df_sample = df_sample.drop(columns=unnamed_columns)
                logger.info(f"Removed UNNAMED_ columns for preview: {unnamed_columns}")

            # Normalize headers
            df_sample = self._normalize_dataframe_headers(df_sample)

            preview_data = {
                "columns": list(df_sample.columns),
                "rows": df_sample.to_dict('records'),
                "total_rows": total_rows,
                "sample_size": actual_rows,
                "file_type": file_type,
                "file_path": file_path
            }

            logger.info(f"Preview data loaded: {actual_rows} rows from {total_rows} total, type: {file_type}")
            return preview_data, None

        except Exception as e:
            logger.error(f"Error reading file for preview: {str(e)}")
            return None, f"Failed to read file: {str(e)}"

    def get_best_file_for_download(self) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Get the best available file path for download based on priority order.

        Priority order:
        1. transformed.csv - If derived columns exist
        2. sampled.csv - If schema detected
        3. extracted.csv - If header detected
        4. original file - Fallback

        Returns:
            Tuple[Optional[str], Optional[str], Optional[str]]: (file_path, file_type, error_message)
        """
        try:
            # Priority 1: transformed sample data
            transformed_path = self.file_utils.generate_transformed_sample_data_path(self.file_record)
            if os.path.exists(transformed_path):
                return transformed_path, "Transformed Data (with derived columns)", None

            # Priority 2: sampled data (schema applied)
            sampled_path = self.file_utils.get_local_sampled_data_path(self.file_record)
            if self.file_record.sampled_data_path:
                self._ensure_file_exists_locally(sampled_path, self.file_record.sampled_data_path)
            if os.path.exists(sampled_path):
                return sampled_path, "Schema Applied Data", None

            # Priority 3: extracted data (header identified)
            extracted_path = self.file_utils.generate_local_extracted_data_path(self.file_record)
            if os.path.exists(extracted_path):
                return extracted_path, "Extracted Data (headers identified)", None

            # Priority 4: original file (fallback)
            original_path = self.file_utils.get_local_file_path(self.file_record)
            self._ensure_file_exists_locally(original_path, self.file_record.storage_path)
            if os.path.exists(original_path):
                return original_path, "Original File", None

            return None, None, "No file available for download"

        except Exception as e:
            logger.error(f"Error getting best file for download: {str(e)}")
            return None, None, f"Failed to get file: {str(e)}"
