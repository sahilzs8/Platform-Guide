"""
Utilities for building column metadata from DataFrames and persisted schema-agent config.
"""
import json
from typing import Any, Dict, List, Optional, Union

import pandas as pd

from app.services.logging_service import get_logger

logger = get_logger(__name__)


def _normalize_schema_config_payload(schema_config: Any) -> Dict[str, Any]:
    """Normalize persisted schema config into a dict with optional ``columns`` list."""
    if isinstance(schema_config, str):
        try:
            schema_config = json.loads(schema_config)
        except json.JSONDecodeError:
            logger.warning("Failed to parse schema config JSON string")
            return {}

    if isinstance(schema_config, dict):
        if isinstance(schema_config.get("columns"), list):
            logger.info(
                "[Schema metadata] Using top-level schema config columns. keys=%s",
                list(schema_config.keys()),
            )
            return schema_config

        transformation_config = schema_config.get("transformation_config")
        if isinstance(transformation_config, dict) and isinstance(transformation_config.get("columns"), list):
            logger.info(
                "[Schema metadata] Using nested transformation_config columns. root_keys=%s transformation_keys=%s",
                list(schema_config.keys()),
                list(transformation_config.keys()),
            )
            return transformation_config

        schema_result = schema_config.get("schema_result")
        if isinstance(schema_result, dict):
            if isinstance(schema_result.get("columns"), list):
                logger.info(
                    "[Schema metadata] Using schema_result columns. schema_result_keys=%s",
                    list(schema_result.keys()),
                )
                return schema_result
            inner_tc = schema_result.get("transformation_config")
            if isinstance(inner_tc, dict) and isinstance(inner_tc.get("columns"), list):
                logger.info(
                    "[Schema metadata] Using schema_result.transformation_config columns. schema_result_keys=%s",
                    list(schema_result.keys()),
                )
                return inner_tc

        logger.warning(
            "[Schema metadata] Schema config loaded but no columns found. keys=%s",
            list(schema_config.keys()),
        )
        return schema_config

    return {}


def _normalize_column_lookup_key(column_name: Any) -> Optional[str]:
    """Normalize column names for resilient schema matching."""
    if not isinstance(column_name, str):
        return None

    normalized = column_name.strip().lower()
    return normalized or None


def _effective_date_formats(schema_column: Dict[str, Any]) -> Optional[List[str]]:
    """
    Return non-empty date format hints from persisted column config.

    Supports ``date_format`` (primary) and ``dateFormat`` for older/alternate payloads.
    """
    raw: Optional[Union[str, List[Any]]] = schema_column.get("date_format")
    if raw is None:
        raw = schema_column.get("dateFormat")

    if raw is None:
        return None

    if isinstance(raw, str):
        raw = [raw]

    if not isinstance(raw, list):
        return None

    out: List[str] = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif item not in (None, ""):
            s = str(item).strip()
            if s:
                out.append(s)

    return out or None


def build_schema_aware_column_metadata(
    df: pd.DataFrame,
    schema_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Per-column stats (counts, sample values) merged with schema-agent column types when available.

    When the schema column definition includes non-empty ``date_format`` (or legacy ``dateFormat``),
    that list is copied into the per-column metadata so downstream agents (e.g. SQL) know the
    source/display format separate from parsed sample values.

    ``schema_config`` may be the raw DB payload (including nested ``transformation_config`` or
    ``schema_result``) or None (pandas dtypes only).
    """
    normalized_schema_config = _normalize_schema_config_payload(schema_config)
    schema_columns = normalized_schema_config.get("columns", [])

    schema_by_target_name: Dict[str, Dict[str, Any]] = {}
    schema_by_source_name: Dict[str, Dict[str, Any]] = {}
    schema_by_target_name_normalized: Dict[str, Dict[str, Any]] = {}
    schema_by_source_name_normalized: Dict[str, Dict[str, Any]] = {}
    for column_config in schema_columns:
        if not isinstance(column_config, dict):
            continue

        target_name = column_config.get("targetName")
        source_name = column_config.get("columnName")

        if isinstance(target_name, str) and target_name:
            schema_by_target_name[target_name] = column_config
            normalized_target_name = _normalize_column_lookup_key(target_name)
            if normalized_target_name:
                schema_by_target_name_normalized[normalized_target_name] = column_config
        if isinstance(source_name, str) and source_name:
            schema_by_source_name[source_name] = column_config
            normalized_source_name = _normalize_column_lookup_key(source_name)
            if normalized_source_name:
                schema_by_source_name_normalized[normalized_source_name] = column_config

    column_info: Dict[str, Dict[str, Any]] = {}
    for col in df.columns:
        col_data = df[col]
        normalized_col = _normalize_column_lookup_key(col)

        schema_column = schema_by_target_name.get(col)
        if not schema_column:
            schema_column = schema_by_source_name.get(col)
        if not schema_column and normalized_col:
            schema_column = schema_by_target_name_normalized.get(normalized_col)
        if not schema_column and normalized_col:
            schema_column = schema_by_source_name_normalized.get(normalized_col)
        if not schema_column:
            schema_column = {}

        declared_data_type = schema_column.get("dataType")
        resolved_data_type = declared_data_type or str(col_data.dtype)

        info: Dict[str, Any] = {
            "column_name": col,
            "data_type": resolved_data_type,
            "unique_count": int(col_data.nunique()),
            "total_count": int(len(col_data)),
        }

        sample_values = [str(v) for v in col_data.dropna().head(3).tolist()]
        if sample_values:
            info["sample_values"] = sample_values

        date_formats = _effective_date_formats(schema_column)
        if date_formats:
            info["date_format"] = date_formats

        column_info[col] = info

    return column_info
