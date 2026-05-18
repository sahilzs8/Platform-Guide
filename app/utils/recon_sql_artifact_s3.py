"""
S3 layout for reconciliation outputs and uploads for SQL (ADK) recon artifacts.

Shared key shape (legacy prefix for bucket compatibility):
  {RECON_OUTPUTS_S3_ROOT}/{user_id}/{file_id_1}_{file_id_2}/outputs/{object_filename}

Code-execution (Python) recon uses the same key helper; object filenames differ.
"""

import logging
import os
from typing import Any, Dict

logger = logging.getLogger(__name__)

# First path segment in S3; unchanged so existing objects and presigns keep working.
RECON_OUTPUTS_S3_ROOT = "beta_recon"

# SQL recon artifact object names (distinct from code-execution recon_results.csv / recon_report.md).
RECON_SQL_ARTIFACT_SUMMARY_FILENAME = "reconciliation_summary.csv"
RECON_SQL_ARTIFACT_RESULT_FILENAME = "reconciliation_result.csv"


def recon_file_pair_outputs_s3_key(
    user_id: str, file_id_1: str, file_id_2: str, object_filename: str
) -> str:
    """Build S3 object key for outputs scoped to a reconciled file pair and user."""
    return f"{RECON_OUTPUTS_S3_ROOT}/{user_id}/{file_id_1}_{file_id_2}/outputs/{object_filename}"


def upload_recon_sql_artifacts_to_s3(
    s3_service: Any,
    user_id: str,
    file_id_1: str,
    file_id_2: str,
    summary_local_path: str,
    result_local_path: str,
) -> Dict[str, Dict[str, str]]:
    """
    Upload SQL recon summary and detailed result CSVs to S3.

    Returns download_urls in the same shape as BetaReconPlugin.upload_output_files_to_s3:
    filename -> {"s3_key", "content_type"}.
    """
    uploaded: Dict[str, Dict[str, str]] = {}

    uploads = [
        (summary_local_path, RECON_SQL_ARTIFACT_SUMMARY_FILENAME),
        (result_local_path, RECON_SQL_ARTIFACT_RESULT_FILENAME),
    ]

    for local_path, logical_name in uploads:
        if not local_path or not os.path.isfile(local_path):
            logger.warning(
                "[recon_sql_artifact] Skip upload — missing file: %s (logical=%s)",
                local_path,
                logical_name,
            )
            continue

        s3_key = recon_file_pair_outputs_s3_key(user_id, file_id_1, file_id_2, logical_name)
        if s3_service.upload_file(local_path, s3_key):
            uploaded[logical_name] = {
                "s3_key": s3_key,
                "content_type": "text/csv",
            }
            logger.info("[recon_sql_artifact] Uploaded %s -> %s", logical_name, s3_key)
        else:
            logger.warning("[recon_sql_artifact] Failed to upload %s to %s", logical_name, s3_key)

    return uploaded
