"""
Validate SQL reconciliation primary outputs for entity-level recon_status rules.

Used by recon_master_tool (Phase F) for post-execution checks and bounded retries.
Aligned with recon_manager._SQL_ENTITY_RECON_STATUSES and reconciliation/SKILL.md.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

from app.services.logging_service import get_logger

logger = get_logger(__name__)

SQL_ENTITY_RECON_STATUSES: Set[str] = {
    "Matched (Perfect)",
    "Matched (with Variance)",
    "Not Found-Table1",
    "Not Found-Table2",
}


def _columns_include_recon_status(columns: Optional[List[Any]]) -> bool:
    if not columns:
        return False
    for c in columns:
        if isinstance(c, str) and c.lower() == "recon_status":
            return True
    return False


def validate_recon_status_values(series: pd.Series) -> Tuple[bool, str]:
    """Return (ok, error_message). Empty series is ok (no rows)."""
    if series.empty:
        return True, ""
    unique = {str(x) for x in series.dropna().unique()}
    bad = unique - SQL_ENTITY_RECON_STATUSES
    if bad:
        sample = ", ".join(sorted(bad)[:5])
        return (
            False,
            f"recon_status contains invalid label(s): {sample}. "
            f"Allowed values only: {', '.join(sorted(SQL_ENTITY_RECON_STATUSES))}.",
        )
    return True, ""


def _distinct_recon_status_from_csv_duckdb(result_path: str, recon_col: str) -> Set[str]:
    """
    Return distinct non-null recon_status labels from a CSV using DuckDB.

    Note: This is intentionally a distinct-label scan (no full-column materialization).
    Any exception should be treated by callers as a signal to fall back to pandas chunking.
    """
    import duckdb

    # Quote column identifier safely for DuckDB.
    # read_csv_auto uses the header row for names; we already resolved recon_col from header.
    col_ident = '"' + recon_col.replace('"', '""') + '"'
    query = f"""
        SELECT DISTINCT {col_ident} AS recon_status
        FROM read_csv_auto(?, header=True)
        WHERE {col_ident} IS NOT NULL
    """
    with duckdb.connect() as conn:
        rows = conn.execute(query, [result_path]).fetchall()
    return {str(r[0]) for r in rows if r and r[0] is not None}


def _distinct_recon_status_from_csv_pandas_chunks(
    result_path: str, recon_col: str, *, chunksize: int = 200_000
) -> Tuple[Optional[Set[str]], Optional[str]]:
    """
    Return (distinct_labels, error_message).

    Reads only `recon_col` in chunks. Early-exits with an error if an invalid label is found.
    Never materializes the full column in memory.
    """
    seen: Set[str] = set()
    try:
        for chunk in pd.read_csv(result_path, usecols=[recon_col], chunksize=chunksize):
            # chunk[recon_col] can be empty; dropna avoids "nan" becoming a string label.
            for v in chunk[recon_col].dropna().unique():
                s = str(v)
                if s not in SQL_ENTITY_RECON_STATUSES:
                    allowed = ", ".join(sorted(SQL_ENTITY_RECON_STATUSES))
                    return (
                        None,
                        f"recon_status contains invalid label(s): {s}. Allowed values only: {allowed}.",
                    )
                seen.add(s)
        return seen, None
    except Exception as e:
        return None, f"Could not read recon_status column from CSV: {e}"


def _validate_recon_status_values_from_csv(result_path: str, recon_col: str) -> Tuple[bool, str]:
    """
    Validate recon_status values from CSV without full-column materialization.

    Strategy:
    - Try DuckDB first to compute distinct labels.
    - On ANY DuckDB failure, fall back to pandas chunked validation with early-exit.
    """
    try:
        distinct = _distinct_recon_status_from_csv_duckdb(result_path, recon_col)
        if not distinct:
            return True, ""
        bad = distinct - SQL_ENTITY_RECON_STATUSES
        if bad:
            sample = ", ".join(sorted(bad)[:5])
            return (
                False,
                f"recon_status contains invalid label(s): {sample}. "
                f"Allowed values only: {', '.join(sorted(SQL_ENTITY_RECON_STATUSES))}.",
            )
        return True, ""
    except Exception as e:
        logger.warning(
            "DuckDB recon_status distinct scan failed; falling back to pandas chunks. path=%s err=%s",
            result_path,
            e,
        )

    distinct, err = _distinct_recon_status_from_csv_pandas_chunks(result_path, recon_col)
    if err:
        return False, err
    return True, ""


def validate_reconciliation_primary_output(sql_payload: Dict[str, Any]) -> Tuple[bool, str]:
    """
    After a successful execute_sql run, ensure the primary CSV has recon_status
    with only entity-level labels from the reconciliation skill.

    If execution did not succeed, validation passes (nothing to check).
    """
    if not sql_payload.get("execution_success"):
        return True, ""

    result_path = sql_payload.get("result_path") or sql_payload.get("primary_result_path")
    result_summary = sql_payload.get("result_summary") or {}
    columns = result_summary.get("columns")

    if result_path and isinstance(result_path, str) and os.path.isfile(result_path):
        try:
            header_df = pd.read_csv(result_path, nrows=0)
            header_cols = list(header_df.columns)
        except Exception as e:
            logger.warning("Could not read reconciliation CSV header %s: %s", result_path, e)
            header_cols = []
        if not _columns_include_recon_status(header_cols):
            return (
                False,
                "Primary reconciliation result CSV must include a column named recon_status "
                "(case-insensitive).",
            )
        recon_col = None
        for c in header_cols:
            if isinstance(c, str) and c.lower() == "recon_status":
                recon_col = c
                break
        if recon_col is None:
            return False, "Could not resolve recon_status column in CSV."

        ok, err = _validate_recon_status_values_from_csv(result_path, recon_col)
        if not ok:
            return False, err
        return True, ""

    if _columns_include_recon_status(columns):
        return True, ""

    return (
        False,
        "Primary reconciliation result must include a recon_status column with entity-level labels. "
        "The executed query output did not list recon_status in the result metadata.",
    )


def recon_status_retry_instruction(validation_error: str) -> str:
    """Append to the user question for a bounded retry of sql_agent_tool."""
    labels = ", ".join(sorted(SQL_ENTITY_RECON_STATUSES))
    return (
        "\n\n---\n"
        "RECONCILIATION OUTPUT FIX (required before finishing):\n"
        f"The last final SQL result failed validation: {validation_error}\n"
        "Use sql_probe_tool to debug, then execute_sql once with a corrected query.\n"
        f"The result MUST include a recon_status column with ONLY these exact labels: {labels}.\n"
        "---\n"
    )
