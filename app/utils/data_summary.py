"""
Utilities for generating summary statistics for tabular data.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pandas as pd
from pandas.api.types import (
    is_bool_dtype,
    is_datetime64_any_dtype,
    is_numeric_dtype,
)


def _format_scalar(value: Any) -> Optional[Any]:
    """
    Convert pandas/numpy scalar values to native Python objects that can be JSON-serialised.
    """
    if pd.isna(value):
        return None
    if isinstance(value, (pd.Timestamp, pd.Timedelta)):
        return value.isoformat()
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:  # pragma: no cover - fall back to str
            return str(value)
    return value


def _determine_column_type(series: pd.Series) -> str:
    """
    Determine the logical column type (numeric/categorical/date) based on pandas dtype.
    """
    if is_datetime64_any_dtype(series):
        return "date"
    if is_numeric_dtype(series) and not is_bool_dtype(series):
        return "numeric"
    return "categorical"


def _summarise_numeric(series: pd.Series) -> Dict[str, Optional[Any]]:
    clean_series = series.dropna()
    return {
        "min": _format_scalar(clean_series.min()) if not clean_series.empty else None,
        "max": _format_scalar(clean_series.max()) if not clean_series.empty else None,
        "mean": _format_scalar(clean_series.mean()) if not clean_series.empty else None,
        "distinct_count": int(series.nunique(dropna=True)),
        "missing_values": int(series.isna().sum()),
    }


def _summarise_date(series: pd.Series) -> Dict[str, Optional[Any]]:
    clean_series = series.dropna()
    return {
        "min": _format_scalar(clean_series.min()) if not clean_series.empty else None,
        "max": _format_scalar(clean_series.max()) if not clean_series.empty else None,
        "missing_values": int(series.isna().sum()),
    }


def _summarise_categorical(series: pd.Series) -> Dict[str, Any]:
    value_counts = series.dropna().value_counts()
    top_values = value_counts.head(5).index.tolist()
    top_values = [str(value) for value in top_values]
    return {
        "distinct_count": int(series.nunique(dropna=True)),
        "top_values": top_values,
        "missing_values": int(series.isna().sum()),
    }


def generate_file_summary(df: Optional[pd.DataFrame]) -> Dict[str, Any]:
    """
    Generate a comprehensive summary for a pandas DataFrame.

    Args:
        df: DataFrame to summarise. If None, the function returns an empty summary.

    Returns:
        Dictionary containing total rows/columns and per-column summaries suitable for JSON serialisation.
    """
    if df is None or df.empty:
        total_columns = 0 if df is None else len(df.columns)
        return {
            "total_rows": 0,
            "total_columns": total_columns,
            "columns": [
                {
                    "name": column,
                    "type": "unknown",
                    "metrics": {
                        "missing_values": 0,
                        "distinct_count": 0,
                    },
                }
                for column in (df.columns if df is not None else [])
            ],
        }

    summaries: List[Dict[str, Any]] = []
    for column_name in df.columns:
        series = df[column_name]
        column_type = _determine_column_type(series)

        if column_type == "numeric":
            metrics = _summarise_numeric(series)
        elif column_type == "date":
            metrics = _summarise_date(series)
        else:
            metrics = _summarise_categorical(series)

        summaries.append(
            {
                "name": column_name,
                "type": column_type,
                "metrics": metrics,
            }
        )

    return {
        "total_rows": int(len(df)),
        "total_columns": int(len(df.columns)),
        "columns": summaries,
    }


