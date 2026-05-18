"""Generate full real-dataset join-key benchmark report for test1..test15.

Usage:
    RUN_JOIN_KEY_REAL_DATASET_REPORT=1 PYTHONPATH=. .venv/bin/pytest \
        app/test/test_join_key_real_dataset_report.py -q -s

Optional (PowerShell) — only some folders, optional dataset root under repo:

    $env:JOIN_KEY_REPORT_TESTS = "13,14,15"
    $env:JOIN_KEY_DATASET_ROOT = "tmp"   # use repo/tmp/testN/ instead of repo/testN/
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.utils.join_key_scorer import score_join_keys


RUN_ENV_VAR = "RUN_JOIN_KEY_REAL_DATASET_REPORT"
DATASET_ROOT_ENV = "JOIN_KEY_DATASET_ROOT"
REPORT_TESTS_ENV = "JOIN_KEY_REPORT_TESTS"
ROOT_DIR = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT_DIR / "tmp"


def _dataset_base() -> Path:
    rel = (os.environ.get(DATASET_ROOT_ENV) or "").strip()
    if not rel or rel == ".":
        return ROOT_DIR
    return (ROOT_DIR / rel).resolve()


def _selected_dataset_pairs() -> list[tuple[str, str, str]]:
    raw = (os.environ.get(REPORT_TESTS_ENV) or "").strip()
    if not raw:
        return list(DATASET_PAIRS)
    wanted: set[str] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        name = part if part.startswith("test") else f"test{part}"
        wanted.add(name)
    pairs = [p for p in DATASET_PAIRS if p[0] in wanted]
    if not pairs:
        raise ValueError(
            f"No DATASET_PAIRS match {REPORT_TESTS_ENV}={raw!r}; "
            f"valid folders: {[p[0] for p in DATASET_PAIRS]}"
        )
    return pairs


DATASET_PAIRS = [
    ("test1", "cashfree_payin.csv", "oms_sample.csv"),
    ("test2", "file1.csv", "file2.csv"),
    ("test3", "Flipkart oms file for test(May 2025).csv", "unicommerce sales data may.csv"),
    ("test4", "Folkhomes - Walmart - Marketplace Report - Jul'25.csv", "Folkhomes - Walmart - Order Report - Jul'25.csv"),
    ("test5", "Tatacliq oms.xlsx", "Tatacliq settlement.xlsx"),
    ("test6", "ERP Raw.csv", "POS File.csv"),
    ("test7", "Easebuzz settlement file.csv", "MPL Deposit Files.csv"),
    ("test8", "Phonepe-sett - Settlement.csv", "Phonepe_sales - Sales.csv"),
    ("test9", "walmart oms new.csv", "walmart settlement.csv"),
    ("test10", "GSE _ledger 25-26.csv", "TRINITY LEDGER 25-26.csv"),
    (
        "test13",
        "Homelane Ledger - HL Ledg.csv",
        "AATHARV Ledger - Vendor Ledger.csv",
    ),
    ("test14", "Decore space.csv", "Homelane Ledger.csv"),
    ("test15", "Homelane_ledger.csv", "Ergomaxx_India_Pvt_Ltd_Ledger.csv"),
]


def _read_easebuzz_settlement(path: Path) -> pd.DataFrame:
    """Read only settled transactions block from Easebuzz settlement file."""
    lines = path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()

    header_idx = None
    for i, line in enumerate(lines):
        if '"#","Easebuzz Trxn ID","Merchant Trxn ID"' in line:
            header_idx = i
            break
    if header_idx is None:
        for i, line in enumerate(lines):
            if "Easebuzz Trxn ID" in line and "Merchant Trxn ID" in line and "Transaction Date" in line:
                header_idx = i
                break
    if header_idx is None:
        raise ValueError(f"Could not locate settled-transactions header in {path}")

    end_idx = None
    for i in range(header_idx + 1, len(lines)):
        if '"REFUND TRANSACTIONS"' in lines[i]:
            end_idx = i
            break

    nrows = None
    if end_idx is not None and end_idx > header_idx:
        nrows = max(0, end_idx - header_idx - 1)

    return pd.read_csv(
        path,
        skiprows=header_idx,
        nrows=nrows,
        low_memory=False,
        encoding="utf-8-sig",
    )


def _read_walmart_settlement(path: Path) -> pd.DataFrame:
    """Remove Walmart metadata row (Number of Lines in file ...)."""
    df = pd.read_csv(path, low_memory=False, encoding="utf-8-sig")
    first_col = str(df.columns[0])
    mask_meta = df[first_col].astype(str).str.contains("Number of Lines in file", na=False)
    if mask_meta.any():
        df = df.loc[~mask_meta].copy()
    return df


def _read_test10_gse(path: Path) -> pd.DataFrame:
    """GSE ledger: legacy files use dd/mm/yyyy in column 1; prod exports omit that filter."""
    df = pd.read_csv(path, low_memory=False, encoding="utf-8-sig")
    first_col = df.columns[0]
    s = df[first_col].astype(str).str.strip()
    mask = s.str.match(r"^\d{2}/\d{2}/\d{4}$", na=False)
    if mask.any():
        return df.loc[mask].copy()
    return df.copy()


def _read_test10_trinity(path: Path) -> pd.DataFrame:
    """Trinity ledger: skip preamble to `Date,Particulars` header (any case); filter to dated rows."""
    lines = path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    header_idx = None
    for i, line in enumerate(lines):
        low = line.lower()
        if low.startswith("date,") and "particulars" in low:
            header_idx = i
            break
    if header_idx is None:
        raise ValueError(f"Could not find header row in {path}")

    df = pd.read_csv(path, skiprows=header_idx, low_memory=False, encoding="utf-8-sig")
    date_col = df.columns[0]
    s = df[date_col].astype(str).str.strip()
    mask = s.str.match(r"^\d{2}-[A-Za-z]{3}-\d{2}$", na=False)
    if mask.any():
        return df.loc[mask].copy()
    return df.copy()


def _read_dataset(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".xlsx":
        df = pd.read_excel(path)
    elif path.name == "Easebuzz settlement file.csv":
        df = _read_easebuzz_settlement(path)
    elif path.name == "walmart settlement.csv":
        df = _read_walmart_settlement(path)
    elif path.name == "GSE _ledger 25-26.csv":
        df = _read_test10_gse(path)
    elif path.name == "TRINITY LEDGER 25-26.csv":
        df = _read_test10_trinity(path)
    else:
        df = pd.read_csv(path, low_memory=False, encoding="utf-8-sig")

    # Normalize blank/whitespace-only headers for readability.
    normalized_cols = []
    for idx, col in enumerate(df.columns):
        label = str(col).strip()
        normalized_cols.append(label if label else f"Unnamed: {idx}")
    df.columns = normalized_cols
    return df


def _format_markdown(results: list[dict[str, Any]], generated_at: str) -> str:
    lines: list[str] = []
    lines.append("# Join Key Real Dataset Insights")
    lines.append("")
    lines.append(f"Generated: {generated_at}")
    lines.append("")
    lines.append("## Execution Summary")
    lines.append("")
    lines.append("| Test | File Pair | df1 (rows x cols) | df2 (rows x cols) | Read (s) | Score (s) |")
    lines.append("|---|---|---:|---:|---:|---:|")
    for rec in results:
        lines.append(
            f"| {rec['test_folder']} | "
            f"`{rec['file1']}` vs `{rec['file2']}` | "
            f"{rec['df1_rows']} x {rec['df1_cols']} | "
            f"{rec['df2_rows']} x {rec['df2_cols']} | "
            f"{rec['read_seconds']:.3f} | {rec['score_wall_seconds']:.3f} |"
        )
    lines.append("")
    lines.append("## Top 5 Candidates By Dataset")
    lines.append("")

    for rec in results:
        lines.append(f"### {rec['test_folder']}")
        lines.append("")
        lines.append("| Rank | Candidate | Confidence | Type | Relationship |")
        lines.append("|---:|---|---:|---|---|")
        for idx, cand in enumerate(rec["top5"], start=1):
            left = " + ".join(cand["df1_columns"])
            right = " + ".join(cand["df2_columns"])
            ctype = "composite" if cand["is_composite"] else "single"
            lines.append(
                f"| {idx} | `{left}` <-> `{right}` | {cand['confidence']:.3f} | "
                f"{ctype} | {cand['relationship_type']} |"
            )
        lines.append("")

    return "\n".join(lines)


@pytest.mark.skipif(
    os.getenv(RUN_ENV_VAR) != "1",
    reason=(
        "Skipped by default because this is a full real-dataset benchmark. "
        f"Set {RUN_ENV_VAR}=1 to run."
    ),
)
def test_generate_real_dataset_insights_report():
    base = _dataset_base()
    pairs = _selected_dataset_pairs()
    for test_folder, file1, file2 in pairs:
        p1 = base / test_folder / file1
        p2 = base / test_folder / file2
        if not p1.exists() or not p2.exists():
            pytest.skip(f"Missing real dataset files: {p1} or {p2}")

    results: list[dict[str, Any]] = []
    for test_folder, file1, file2 in pairs:
        p1 = base / test_folder / file1
        p2 = base / test_folder / file2

        print(f"[START] {test_folder}: {file1} vs {file2}")

        t_read = time.perf_counter()
        df1 = _read_dataset(p1)
        df2 = _read_dataset(p2)
        read_seconds = time.perf_counter() - t_read

        t_score = time.perf_counter()
        scored = score_join_keys(df1, df2)
        score_wall_seconds = time.perf_counter() - t_score

        top5 = []
        for cand in scored.candidates[:5]:
            top5.append(
                {
                    "df1_columns": cand.df1_columns,
                    "df2_columns": cand.df2_columns,
                    "confidence": round(float(cand.confidence), 3),
                    "is_composite": bool(cand.is_composite),
                    "relationship_type": cand.relationship_type,
                }
            )

        rec = {
            "test_folder": test_folder,
            "file1": file1,
            "file2": file2,
            "df1_rows": int(df1.shape[0]),
            "df1_cols": int(df1.shape[1]),
            "df2_rows": int(df2.shape[0]),
            "df2_cols": int(df2.shape[1]),
            "read_seconds": round(read_seconds, 3),
            "score_wall_seconds": round(score_wall_seconds, 3),
            "score_elapsed_seconds": round(float(scored.elapsed_seconds), 3),
            "pairs_evaluated": int(scored.pairs_evaluated),
            "composite_keys_searched": bool(scored.composite_keys_searched),
            "top5": top5,
        }
        results.append(rec)

        print(
            f"[DONE] {test_folder}: read={rec['read_seconds']}s score={rec['score_wall_seconds']}s "
            f"shape=({rec['df1_rows']}x{rec['df1_cols']}) vs ({rec['df2_rows']}x{rec['df2_cols']})"
        )

    generated_at = datetime.now().isoformat(timespec="seconds")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    json_path = REPORT_DIR / f"join_key_real_dataset_insights_{stamp}.json"
    md_path = REPORT_DIR / f"join_key_real_dataset_insights_{stamp}.md"
    latest_json = REPORT_DIR / "join_key_real_dataset_insights_latest.json"
    latest_md = REPORT_DIR / "join_key_real_dataset_insights_latest.md"

    json_payload = json.dumps(results, indent=2)
    md_payload = _format_markdown(results, generated_at)

    json_path.write_text(json_payload, encoding="utf-8")
    md_path.write_text(md_payload, encoding="utf-8")
    latest_json.write_text(json_payload, encoding="utf-8")
    latest_md.write_text(md_payload, encoding="utf-8")

    print(f"[INSIGHTS_JSON] {json_path}")
    print(f"[INSIGHTS_MD] {md_path}")
    print(f"[INSIGHTS_JSON_LATEST] {latest_json}")
    print(f"[INSIGHTS_MD_LATEST] {latest_md}")
    print("")
    print("SUMMARY")
    for rec in results:
        print(
            f"{rec['test_folder']} | {rec['file1']} ({rec['df1_rows']}x{rec['df1_cols']}) | "
            f"{rec['file2']} ({rec['df2_rows']}x{rec['df2_cols']}) | "
            f"read={rec['read_seconds']}s | score={rec['score_wall_seconds']}s"
        )
    print("")
    print("TOP5")
    for rec in results:
        print(f"\n{rec['test_folder']}")
        for idx, cand in enumerate(rec["top5"], start=1):
            left = " + ".join(cand["df1_columns"])
            right = " + ".join(cand["df2_columns"])
            ctype = "composite" if cand["is_composite"] else "single"
            print(
                f"{idx}. {left} <-> {right} | "
                f"conf={cand['confidence']:.3f} | {ctype} | rel={cand['relationship_type']}"
            )

    assert len(results) == len(pairs)
    assert latest_json.exists()
    assert latest_md.exists()
