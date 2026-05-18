"""Generate and validate synthetic join-key cascade scenarios.

Usage:
    RUN_JOIN_KEY_SYNTHETIC_CASCADE_REPORT=1 PYTHONPATH=. .venv/bin/pytest \
        app/test/test_join_key_synthetic_cascade_report.py -q -s
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from app.utils.join_key_scorer import (
    SyntheticScenarioExpectation,
    SyntheticTierExpectation,
    generate_synthetic_cascade_scenarios,
    score_join_keys,
    write_synthetic_cascade_scenarios,
)


RUN_ENV_VAR = "RUN_JOIN_KEY_SYNTHETIC_CASCADE_REPORT"
ROOT_DIR = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT_DIR / "tmp"
DATASET_DIR = REPORT_DIR / "join_key_synthetic_cascade"


def _candidate_payload(candidate) -> dict[str, Any]:
    return {
        "df1_columns": list(candidate.df1_columns),
        "df2_columns": list(candidate.df2_columns),
        "confidence": round(float(candidate.confidence), 3),
        "match_mode": candidate.match_mode,
        "is_composite": bool(candidate.is_composite),
        "relationship_type": candidate.relationship_type,
    }


def _tier_payload(tier) -> dict[str, Any]:
    return {
        "tier": int(tier.tier),
        "role": tier.role,
        "df1_columns": list(tier.df1_columns),
        "df2_columns": list(tier.df2_columns),
        "confidence": round(float(tier.confidence), 3),
        "match_mode": tier.match_mode,
        "source": tier.source,
        "incremental_coverage_rate_df1": round(float(tier.incremental_coverage_rate_df1), 3),
        "incremental_coverage_rate_df2": round(float(tier.incremental_coverage_rate_df2), 3),
        "cumulative_coverage_rate_df1": round(float(tier.cumulative_coverage_rate_df1), 3),
        "cumulative_coverage_rate_df2": round(float(tier.cumulative_coverage_rate_df2), 3),
    }


def _assert_expected_top1(rec: dict[str, Any], expectation: SyntheticScenarioExpectation) -> None:
    top1 = rec["top5"][0]
    assert _normalized_columns(top1["df1_columns"]) == _normalized_columns(expectation.top1_df1_columns)
    assert _normalized_columns(top1["df2_columns"]) == _normalized_columns(expectation.top1_df2_columns)
    if expectation.top1_match_mode:
        assert top1["match_mode"] == expectation.top1_match_mode


def _assert_expected_tiers(rec: dict[str, Any], expectation: SyntheticScenarioExpectation) -> None:
    tiers = rec["cascade"]["tiers"]
    assert len(tiers) >= expectation.min_tiers
    if expectation.max_tiers is not None:
        assert len(tiers) <= expectation.max_tiers

    for expected_tier, actual_tier in zip(expectation.tiers, tiers, strict=False):
        _assert_tier(actual_tier, expected_tier)


def _assert_tier(actual_tier: dict[str, Any], expected_tier: SyntheticTierExpectation) -> None:
    assert _normalized_columns(actual_tier["df1_columns"]) == _normalized_columns(expected_tier.df1_columns)
    assert _normalized_columns(actual_tier["df2_columns"]) == _normalized_columns(expected_tier.df2_columns)
    if expected_tier.match_mode:
        assert actual_tier["match_mode"] == expected_tier.match_mode
    if expected_tier.source:
        assert actual_tier["source"] == expected_tier.source


def _normalized_columns(columns: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    return tuple(sorted(columns))


def _format_markdown(results: list[dict[str, Any]], generated_at: str) -> str:
    lines: list[str] = []
    lines.append("# Join Key Synthetic Cascade Report")
    lines.append("")
    lines.append(f"Generated: {generated_at}")
    lines.append("")
    lines.append("## Scenario Summary")
    lines.append("")
    lines.append("| Scenario | df1 (rows x cols) | df2 (rows x cols) | Score (s) | Top 1 | Tiers |")
    lines.append("|---|---:|---:|---:|---|---:|")

    for rec in results:
        top1 = rec["top5"][0]
        top1_label = f"`{' + '.join(top1['df1_columns'])}` ↔ `{' + '.join(top1['df2_columns'])}`"
        tier_count = len(rec["cascade"]["tiers"])
        lines.append(
            f"| {rec['scenario']} | "
            f"{rec['df1_rows']} x {rec['df1_cols']} | "
            f"{rec['df2_rows']} x {rec['df2_cols']} | "
            f"{rec['score_wall_seconds']:.3f} | {top1_label} | {tier_count} |"
        )

    lines.append("")
    lines.append("## Scenario Details")
    lines.append("")

    for rec in results:
        lines.append(f"### {rec['scenario']}")
        lines.append("")
        lines.append(rec["description"])
        lines.append("")
        lines.append("| Rank | Candidate | Confidence | Match | Type | Relationship |")
        lines.append("|---:|---|---:|---|---|---|")
        for idx, cand in enumerate(rec["top5"], start=1):
            lines.append(
                f"| {idx} | "
                f"`{' + '.join(cand['df1_columns'])}` ↔ `{' + '.join(cand['df2_columns'])}` | "
                f"{cand['confidence']:.3f} | {cand['match_mode']} | "
                f"{'composite' if cand['is_composite'] else 'single'} | "
                f"{cand['relationship_type']} |"
            )
        lines.append("")
        lines.append("| Tier | Role | Key | Match | Source | Inc df1 | Inc df2 | Cum df1 | Cum df2 |")
        lines.append("|---:|---|---|---|---|---:|---:|---:|---:|")
        for tier in rec["cascade"]["tiers"]:
            lines.append(
                f"| {tier['tier']} | {tier['role']} | "
                f"`{' + '.join(tier['df1_columns'])}` ↔ `{' + '.join(tier['df2_columns'])}` | "
                f"{tier['match_mode']} | {tier['source']} | "
                f"{tier['incremental_coverage_rate_df1']:.3f} | "
                f"{tier['incremental_coverage_rate_df2']:.3f} | "
                f"{tier['cumulative_coverage_rate_df1']:.3f} | "
                f"{tier['cumulative_coverage_rate_df2']:.3f} |"
            )
        lines.append("")

    return "\n".join(lines)


@pytest.mark.skipif(
    os.getenv(RUN_ENV_VAR) != "1",
    reason=(
        "Skipped by default because this is a synthetic benchmark/report run. "
        f"Set {RUN_ENV_VAR}=1 to run."
    ),
)
def test_generate_synthetic_cascade_report():
    scenarios = generate_synthetic_cascade_scenarios()
    manifest = write_synthetic_cascade_scenarios(DATASET_DIR)

    assert len(manifest) == len(scenarios)

    results: list[dict[str, Any]] = []
    for scenario in scenarios:
        print(f"[START] {scenario.name}: {scenario.df1.shape} vs {scenario.df2.shape}")

        t_score = time.perf_counter()
        scored = score_join_keys(scenario.df1, scenario.df2)
        score_wall_seconds = time.perf_counter() - t_score

        top5 = [_candidate_payload(candidate) for candidate in scored.candidates[:5]]
        cascade_tiers = (
            [_tier_payload(tier) for tier in scored.cascade_strategy.tiers]
            if scored.cascade_strategy
            else []
        )

        rec = {
            "scenario": scenario.name,
            "description": scenario.description,
            "df1_rows": int(scenario.df1.shape[0]),
            "df1_cols": int(scenario.df1.shape[1]),
            "df2_rows": int(scenario.df2.shape[0]),
            "df2_cols": int(scenario.df2.shape[1]),
            "score_wall_seconds": score_wall_seconds,
            "top5": top5,
            "cascade": {
                "tiers": cascade_tiers,
                "warnings": list(scored.cascade_strategy.warnings) if scored.cascade_strategy else [],
            },
            "expectation": scenario.to_metadata()["expectation"],
        }
        results.append(rec)

        assert top5, f"{scenario.name} returned no candidates"
        _assert_expected_top1(rec, scenario.expectation)
        _assert_expected_tiers(rec, scenario.expectation)
        print(f"[OK] {scenario.name}: top1={top5[0]['df1_columns']}↔{top5[0]['df2_columns']}")

    generated_at = datetime.now().isoformat(timespec="seconds")
    payload = {
        "generated_at": generated_at,
        "scenario_count": len(results),
        "results": results,
    }
    json_path = REPORT_DIR / "join_key_synthetic_cascade_report.json"
    md_path = REPORT_DIR / "join_key_synthetic_cascade_report.md"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_path.write_text(_format_markdown(results, generated_at), encoding="utf-8")
