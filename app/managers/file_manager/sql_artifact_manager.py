from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

import pandas as pd

from app.services.logging_service import get_logger
from app.services.s3_service import S3Service

logger = get_logger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _sanitize_path_component(value: Optional[str], fallback: str) -> str:
    raw = (value or "").strip()
    if not raw:
        raw = fallback

    sanitized = "".join(ch if ch.isalnum() or ch in {"_", "-", "."} else "_" for ch in raw)
    sanitized = sanitized.strip("._") or fallback
    return sanitized


@dataclass
class SQLArtifactMetadata:
    artifact_id: str
    request_message_id: Optional[str]
    query_id: str
    purpose: str
    sql_query: str
    local_path: str
    s3_key: Optional[str]
    row_count: int
    column_count: int
    columns: List[str]
    created_at: str
    expires_at: Optional[str]
    content_type: str = "text/csv"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_output_file(self) -> Dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "request_message_id": self.request_message_id,
            "query_id": self.query_id,
            "purpose": self.purpose,
            "sql_query": self.sql_query,
            "filename": Path(self.local_path).name,
            "local_path": self.local_path,
            "s3_key": self.s3_key,
            "content_type": self.content_type,
            "row_count": self.row_count,
            "column_count": self.column_count,
            "columns": list(self.columns),
            "created_at": self.created_at,
            "expires_at": self.expires_at,
        }


class SQLArtifactManager:
    """Manage request-scoped SQL execution artifacts and output metadata."""

    FINAL_PURPOSE = "final"
    CANDIDATE_PURPOSE = "candidate"
    INTERMEDIATE_PROBE_PURPOSE = "intermediate_probe"
    SUPPORTED_PURPOSES = {
        FINAL_PURPOSE,
        CANDIDATE_PURPOSE,
        INTERMEDIATE_PROBE_PURPOSE,
    }

    def __init__(
        self,
        *,
        user_id: str,
        project_id: str,
        request_message_id: Optional[str],
        s3_service: Optional[S3Service] = None,
        retention_hours: Optional[int] = None,
    ) -> None:
        self.user_id = str(user_id)
        self.project_id = str(project_id)
        self.request_message_id = request_message_id
        self.s3_service = s3_service or S3Service()
        self.retention_hours = retention_hours or int(os.getenv("SQL_ARTIFACT_RETENTION_HOURS", "24"))
        self._artifacts_by_id: Dict[str, SQLArtifactMetadata] = {}
        self._artifacts_by_query_id: Dict[str, str] = {}

        base_dir = Path(tempfile.gettempdir()).resolve() / "sql_artifacts"
        request_dir = _sanitize_path_component(request_message_id, "no_request")
        self.base_dir = (
            base_dir
            / _sanitize_path_component(self.user_id, "unknown_user")
            / _sanitize_path_component(self.project_id, "unknown_project")
            / request_dir
        )
        self.base_dir.mkdir(parents=True, exist_ok=True)

        self._cleanup_stale_directories(base_dir)

    def write_query_result(
        self,
        *,
        query_id: str,
        purpose: str,
        sql_query: str,
        result_df: pd.DataFrame,
    ) -> SQLArtifactMetadata:
        if purpose not in self.SUPPORTED_PURPOSES:
            raise ValueError(f"Unsupported SQL artifact purpose: {purpose}")

        created_at = _utc_now()
        expires_at = (
            created_at + timedelta(hours=self.retention_hours)
            if purpose != self.FINAL_PURPOSE
            else None
        )
        artifact_id = uuid4().hex
        filename = f"{_sanitize_path_component(query_id, 'query')}.csv"
        local_path = self.base_dir / filename
        local_path.parent.mkdir(parents=True, exist_ok=True)
        result_df.to_csv(local_path, index=False)

        metadata = SQLArtifactMetadata(
            artifact_id=artifact_id,
            request_message_id=self.request_message_id,
            query_id=query_id,
            purpose=purpose,
            sql_query=sql_query,
            local_path=str(local_path),
            s3_key=None,
            row_count=int(len(result_df)),
            column_count=int(len(result_df.columns)),
            columns=[str(col) for col in result_df.columns.tolist()],
            created_at=created_at.isoformat(),
            expires_at=expires_at.isoformat() if expires_at else None,
        )
        if purpose == self.FINAL_PURPOSE:
            metadata.s3_key = self._upload_final_output(metadata)
        self._artifacts_by_id[artifact_id] = metadata
        self._artifacts_by_query_id[query_id] = artifact_id
        self._persist_manifest()
        return metadata

    def promote_candidate_to_final(self, *, artifact_id: Optional[str] = None, query_id: Optional[str] = None) -> Optional[SQLArtifactMetadata]:
        metadata = self._get_artifact(artifact_id=artifact_id, query_id=query_id)
        if metadata is None:
            return None

        metadata.purpose = self.FINAL_PURPOSE
        metadata.expires_at = None
        metadata.s3_key = self._upload_final_output(metadata)
        self._persist_manifest()
        return metadata

    def list_final_outputs(self) -> List[Dict[str, Any]]:
        final_artifacts = [
            artifact.to_output_file()
            for artifact in self._artifacts_by_id.values()
            if artifact.purpose == self.FINAL_PURPOSE
        ]
        final_artifacts.sort(key=lambda item: item.get("created_at") or "")
        return final_artifacts

    def list_execution_history(self) -> List[Dict[str, Any]]:
        history = [artifact.to_dict() for artifact in self._artifacts_by_id.values()]
        history.sort(key=lambda item: item.get("created_at") or "")
        return history

    def cleanup_expired_intermediate_artifacts(self, *, force: bool = False) -> int:
        now = _utc_now()
        removed = 0

        for artifact_id, artifact in list(self._artifacts_by_id.items()):
            if artifact.purpose == self.FINAL_PURPOSE:
                continue

            expires_at = None
            if artifact.expires_at:
                try:
                    expires_at = datetime.fromisoformat(artifact.expires_at)
                except ValueError:
                    expires_at = now

            if not force and expires_at and expires_at > now:
                continue

            try:
                Path(artifact.local_path).unlink(missing_ok=True)
            except Exception as exc:
                logger.warning("Failed to remove SQL artifact %s: %s", artifact.local_path, exc)

            removed += 1
            self._artifacts_by_id.pop(artifact_id, None)
            self._artifacts_by_query_id.pop(artifact.query_id, None)

        if removed:
            self._persist_manifest()
        return removed

    def close(self) -> None:
        self.cleanup_expired_intermediate_artifacts(force=True)

    def _get_artifact(
        self,
        *,
        artifact_id: Optional[str] = None,
        query_id: Optional[str] = None,
    ) -> Optional[SQLArtifactMetadata]:
        if artifact_id and artifact_id in self._artifacts_by_id:
            return self._artifacts_by_id[artifact_id]

        if query_id and query_id in self._artifacts_by_query_id:
            return self._artifacts_by_id.get(self._artifacts_by_query_id[query_id])

        return None

    def _upload_final_output(self, metadata: SQLArtifactMetadata) -> Optional[str]:
        if not self.s3_service:
            return None

        request_part = _sanitize_path_component(self.request_message_id, "no_request")
        filename = Path(metadata.local_path).name
        s3_key = "/".join(
            [
                "sql_results",
                _sanitize_path_component(self.user_id, "unknown_user"),
                _sanitize_path_component(self.project_id, "unknown_project"),
                request_part,
                filename,
            ]
        )

        try:
            if self.s3_service.upload_file(metadata.local_path, s3_key):
                return s3_key
        except Exception as exc:
            logger.error("Failed to upload SQL output artifact %s to S3: %s", metadata.local_path, exc)

        return None

    def _persist_manifest(self) -> None:
        manifest_path = self.base_dir / "manifest.json"
        payload = {
            "user_id": self.user_id,
            "project_id": self.project_id,
            "request_message_id": self.request_message_id,
            "artifacts": self.list_execution_history(),
        }
        try:
            manifest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to persist SQL artifact manifest %s: %s", manifest_path, exc)

    def _cleanup_stale_directories(self, base_dir: Path) -> None:
        cutoff = _utc_now() - timedelta(hours=self.retention_hours)
        if not base_dir.exists():
            return

        try:
            for request_dir in base_dir.glob("*/*/*"):
                try:
                    modified_at = datetime.fromtimestamp(request_dir.stat().st_mtime, tz=timezone.utc)
                except FileNotFoundError:
                    continue

                if modified_at >= cutoff:
                    continue

                shutil.rmtree(request_dir, ignore_errors=True)
        except Exception as exc:
            logger.warning("Failed to cleanup stale SQL artifact directories under %s: %s", base_dir, exc)
