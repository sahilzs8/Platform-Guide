"""
Deterministic SQL recon markdown for user-facing surfaces: summary heading + match-status table only.
"""

from __future__ import annotations

from typing import Any, Dict, Optional


def _md_cell(value: Any) -> str:
    s = "" if value is None else str(value)
    return s.replace("|", "\\|")


def _segment_count(recon_result_count: Dict[str, Any], key: str) -> int:
    seg = recon_result_count.get(key)
    if isinstance(seg, dict):
        try:
            return int(seg.get("count", 0) or 0)
        except (TypeError, ValueError):
            return 0
    return 0


def _pct(count: int, total: int) -> str:
    if total <= 0:
        return "0%"
    return f"{round(100.0 * count / total, 2)}%"


def build_recon_report_markdown(
    recon_result_count: Optional[Dict[str, Any]],
    file_label_1: str,
    file_label_2: str,
) -> str:
    """
    Compact markdown: ## Summary + match-status table only (no report chrome or extra sections).

    recon_result_count matches ReconController.process_reconciliation output:
    matched_perfect, matched_variance, not_found_sys_a, not_found_sys_b, total_count

    Semantics (table1 = file A, table2 = file B):
    - not_found_sys_a → "Not Found in [File A]"
    - not_found_sys_b → "Not Found in [File B]"
    """
    data = recon_result_count if isinstance(recon_result_count, dict) else {}

    total = int(data.get("total_count", 0) or 0)
    perfect = _segment_count(data, "matched_perfect")
    variance = _segment_count(data, "matched_variance")
    not_in_b = _segment_count(data, "not_found_sys_b")
    not_in_a = _segment_count(data, "not_found_sys_a")

    b = _md_cell(file_label_2)
    a = _md_cell(file_label_1)

    lines = [
        "## Summary",
        "",
        "| Match Status | Count | Percentage |",
        "|---|---:|---:|",
        f"| Matched (Perfect) | {perfect} | {_pct(perfect, total)} |",
        f"| Matched (with Variance) | {variance} | {_pct(variance, total)} |",
        f"| Not Found in {b} | {not_in_b} | {_pct(not_in_b, total)} |",
        f"| Not Found in {a} | {not_in_a} | {_pct(not_in_a, total)} |",
        f"| **Total records** | **{total}** | **100%** |",
        "",
    ]
    return "\n".join(lines)


def total_rows_from_file_metadata(file_metadata: Any) -> Optional[int]:
    """Best-effort row total from File.file_metadata JSON."""
    if not file_metadata or not isinstance(file_metadata, dict):
        return None
    for key in ("total_rows", "row_count", "n_rows", "num_rows", "rows"):
        v = file_metadata.get(key)
        if isinstance(v, int) and v >= 0:
            return v
        if isinstance(v, float) and v >= 0:
            return int(v)
    return None
