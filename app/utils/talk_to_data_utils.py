"""
Talk-to-Data Helper Utilities

Provides workspace management, file operations, and metadata extraction
for incremental execution mode with comprehensive security guards.
"""

import os
import shutil
import tempfile
import pandas as pd
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, List
from app.services.logging_service import get_logger
from app.models.talk_to_data import FileVersionMetadata
from app.utils.pandas_utils import DataFrameReader
import json

logger = get_logger(__name__)


class TalkToDataUtils:
    """Utilities for managing incremental execution workspace"""

    @staticmethod
    def _validate_path_security(target_path: Path, base_dir: Path) -> Tuple[bool, Optional[str]]:
        """
        Validate path is within base directory and contains no traversal attempts.

        Args:
            target_path: Path to validate (should be resolved)
            base_dir: Trusted base directory (should be resolved)

        Returns:
            Tuple of (is_valid, error_message)
        """
        # Check for '..' components
        if any(part == '..' for part in target_path.parts):
            return False, f"Path contains '..' traversal: {target_path}"

        # Check if path is within base directory (Python 3.9+)
        try:
            if not target_path.is_relative_to(base_dir):
                return False, f"Path is outside base directory: {target_path}"
        except AttributeError:
            # Fallback for Python < 3.9
            if not str(target_path).startswith(str(base_dir)):
                return False, f"Path is outside base directory: {target_path}"

        return True, None

    @staticmethod
    def get_workspace_dir(user_id: str, file_id: str) -> Path:
        """
        Get workspace directory for incremental execution.

        Structure: tmp/<user_id>/<file_id>/talk_to_data/

        Args:
            user_id: User identifier
            file_id: File identifier

        Returns:
            Path object for workspace directory

        Raises:
            ValueError: If path validation fails
        """
        base_dir = Path(tempfile.gettempdir()).resolve()
        workspace = (base_dir / user_id / file_id / "talk_to_data").resolve()

        # Security validation
        is_valid, error = TalkToDataUtils._validate_path_security(workspace, base_dir)
        if not is_valid:
            logger.error(f"[SECURITY] Invalid workspace path: {error}")
            raise ValueError(error)

        return workspace

    @staticmethod
    def get_current_path(user_id: str, file_id: str) -> str:
        """
        Get path to current version CSV.

        Args:
            user_id: User identifier
            file_id: File identifier

        Returns:
            Absolute path string to current.csv
        """
        workspace = TalkToDataUtils.get_workspace_dir(user_id, file_id)
        workspace.mkdir(parents=True, exist_ok=True)
        return str(workspace / "current.csv")

    @staticmethod
    def get_candidate_path(user_id: str, file_id: str) -> str:
        """
        Get path to candidate version CSV.

        Args:
            user_id: User identifier
            file_id: File identifier

        Returns:
            Absolute path string to candidate.csv
        """
        workspace = TalkToDataUtils.get_workspace_dir(user_id, file_id)
        workspace.mkdir(parents=True, exist_ok=True)
        return str(workspace / "candidate.csv")

    @staticmethod
    def get_history_path(user_id: str, file_id: str, step: int) -> str:
        """
        Get path to historical version CSV for a specific step.

        Args:
            user_id: User identifier
            file_id: File identifier
            step: Step number

        Returns:
            Absolute path string to step_{N}.csv
        """
        workspace = TalkToDataUtils.get_workspace_dir(user_id, file_id)
        workspace.mkdir(parents=True, exist_ok=True)
        return str(workspace / f"step_{step}.csv")

    @staticmethod
    def ensure_workspace_exists(user_id: str, file_id: str) -> bool:
        """
        Create workspace directory structure if it doesn't exist.

        Args:
            user_id: User identifier
            file_id: File identifier

        Returns:
            True if workspace exists or was created successfully
        """
        try:
            workspace = TalkToDataUtils.get_workspace_dir(user_id, file_id)
            workspace.mkdir(parents=True, exist_ok=True)
            logger.info(f"[Workspace] Ensured workspace exists: {workspace}")
            return True
        except Exception as e:
            logger.error(f"[Workspace] Failed to create workspace: {e}")
            return False

    @staticmethod
    def copy_file(src: str, dest: str) -> bool:
        """
        Safe file copy with validation.

        Args:
            src: Source file path
            dest: Destination file path

        Returns:
            True if copy successful, False otherwise
        """
        try:
            if not os.path.exists(src):
                logger.error(f"[Copy] Source file does not exist: {src}")
                return False

            # Ensure destination directory exists
            dest_dir = os.path.dirname(dest)
            os.makedirs(dest_dir, exist_ok=True)

            # Perform copy
            shutil.copy2(src, dest)
            logger.info(f"[Copy] Successfully copied {src} -> {dest}")
            return True

        except Exception as e:
            logger.error(f"[Copy] Failed to copy file: {e}")
            return False

    @staticmethod
    def compute_metadata(
        file_path: str,
        table_name: str,
        file_id: str,
        sample_size: int = 5
    ) -> Optional[FileVersionMetadata]:
        """
        Read CSV and extract metadata for version tracking.

        Args:
            file_path: Path to CSV file
            table_name: Table name for this file
            file_id: File identifier
            sample_size: Number of sample rows to include

        Returns:
            FileVersionMetadata object or None if read fails
        """
        try:
            df_reader = DataFrameReader()
            df = df_reader.read(file_path)

            # CRITICAL: Distinguish between read failure (None) and legitimate empty results (df.empty)
            if df is None:
                logger.warning(f"[Metadata] Failed to read dataframe at {file_path}")
                return None

            # Handle legitimate empty results (e.g., filters that remove all rows)
            # These should still be stageable/promotable with row_count=0
            if df.empty:
                logger.info(f"[Metadata] Empty result (0 rows) at {file_path} - creating metadata")
                # Create metadata with zero rows but valid schema
                return FileVersionMetadata(
                    file_id=file_id,
                    table_name=table_name,
                    version_path=file_path,
                    row_count=0,
                    column_count=len(df.columns) if hasattr(df, 'columns') else 0,
                    columns=list(df.columns) if hasattr(df, 'columns') else [],
                    sample_rows=[],  # No sample rows for empty result
                    data_types={col: str(dtype) for col, dtype in df.dtypes.items()} if hasattr(df, 'dtypes') else {}
                )

            # Extract basic stats for non-empty results
            row_count = len(df)
            column_count = len(df.columns)
            columns = list(df.columns)

            # Get sample rows
            sample_rows = None
            if row_count > 0:
                sample_df = df.head(sample_size)
                # Handle timestamps in sample data
                sample_json = sample_df.to_json(orient='records', date_format='iso')
                sample_rows = json.loads(sample_json)

            # Get data types
            data_types = {col: str(dtype) for col, dtype in df.dtypes.items()}

            metadata = FileVersionMetadata(
                file_id=file_id,
                table_name=table_name,
                version_path=file_path,
                row_count=row_count,
                column_count=column_count,
                columns=columns,
                sample_rows=sample_rows,
                data_types=data_types
            )

            logger.info(
                f"[Metadata] Computed for {table_name}: "
                f"{row_count} rows, {column_count} columns"
            )
            return metadata

        except Exception as e:
            logger.error(f"[Metadata] Failed to compute metadata for {file_path}: {e}")
            return None

    @staticmethod
    def cleanup_workspace(user_id: str, file_id: Optional[str] = None) -> bool:
        """
        Remove temporary files with comprehensive security checks.

        Args:
            user_id: User identifier
            file_id: Optional file identifier. If None, cleans all files for user.

        Returns:
            True if cleanup successful, False otherwise
        """
        try:
            # GUARD 1: Establish trusted base directory
            base_dir = Path(tempfile.gettempdir()).resolve()

            # GUARD 2: Build target path
            if file_id:
                target = (base_dir / user_id / file_id / "talk_to_data").resolve()
            else:
                target = (base_dir / user_id).resolve()

            # GUARD 3: Path traversal protection
            is_valid, error = TalkToDataUtils._validate_path_security(target, base_dir)
            if not is_valid:
                logger.error(f"[SECURITY] Cleanup blocked: {error}")
                return False

            # GUARD 4: Read-only mode check
            if os.getenv("READ_ONLY_MODE") == "true":
                logger.warning("[CLEANUP] Read-only mode, skipping cleanup")
                return False

            # Safe to delete
            if target.exists():
                logger.info(f"[CLEANUP] Removing {target}")
                shutil.rmtree(target)
                logger.info(f"[CLEANUP] Successfully removed {target}")
                return True
            else:
                logger.debug(f"[CLEANUP] Nothing to remove at {target}")
                return True

        except Exception as e:
            logger.error(f"[CLEANUP] Failed to cleanup workspace: {e}")
            return False

    @staticmethod
    def is_workspace_file(file_path: str) -> bool:
        """
        Check if a file path is within the talk_to_data workspace.

        Args:
            file_path: Path to check

        Returns:
            True if file is in workspace, False otherwise
        """
        try:
            base_dir = Path(tempfile.gettempdir()).resolve()
            target = Path(file_path).resolve()

            # Check if path contains talk_to_data directory
            return "talk_to_data" in target.parts and target.is_relative_to(base_dir)
        except Exception:
            return False
