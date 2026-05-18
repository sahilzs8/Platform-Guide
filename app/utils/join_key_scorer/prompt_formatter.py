"""Prompt formatter for injecting join key hints into the recon agent prompt."""

from __future__ import annotations

from typing import Any, List, Optional

from .models import CascadedJoinTier, JoinKeyScoringResult, ScoredJoinKeyCandidate


def format_statistical_hints(
    result: JoinKeyScoringResult,
    candidates_override: Optional[List[ScoredJoinKeyCandidate]] = None,
) -> str:
    """Format full statistical hints for the recon agent prompt."""
    lines = ["## STATISTICAL HINTS", ""]

    candidates = candidates_override if candidates_override is not None else result.candidates[:5]
    if candidates:
        lines.append("### Candidate Join Keys")
        lines.append("These are HINTS. Validate and override if better keys exist.")
        lines.append("")
        for i, candidate in enumerate(candidates, 1):
            lines.append(_format_candidate(i, candidate))
            lines.append("")
    else:
        lines.append("### Candidate Join Keys")
        lines.append("No join key candidates identified by statistical analysis.")
        lines.append("")

    lines.append("### Column Statistics (summary)")
    df1_cols = [(k.replace("df1.", "", 1), v) for k, v in result.column_profiles.items() if k.startswith("df1.")]
    df2_cols = [(k.replace("df2.", "", 1), v) for k, v in result.column_profiles.items() if k.startswith("df2.")]
    if df1_cols:
        lines.append("- Left:")
        for col, prof in df1_cols:
            lines.append(
                f"  - {col}: uniqueness={prof.uniqueness_ratio:.2f}, null_rate={prof.null_rate:.2f}, semantic={prof.semantic_type}"
            )
    if df2_cols:
        lines.append("- Right:")
        for col, prof in df2_cols:
            lines.append(
                f"  - {col}: uniqueness={prof.uniqueness_ratio:.2f}, null_rate={prof.null_rate:.2f}, semantic={prof.semantic_type}"
            )
    lines.append("")

    amount_1 = [col for col, prof in df1_cols if prof.semantic_type == "measure"]
    amount_2 = [col for col, prof in df2_cols if prof.semantic_type == "measure"]
    lines.append("### Amount Columns (semantic_type=measure)")
    lines.append(f"- File 1: {amount_1 if amount_1 else 'none'}")
    lines.append(f"- File 2: {amount_2 if amount_2 else 'none'}")
    lines.append("")

    date_1 = [
        col
        for col, prof in df1_cols
        if prof.semantic_type == "temporal" or prof.dtype_category == "datetime"
    ]
    date_2 = [
        col
        for col, prof in df2_cols
        if prof.semantic_type == "temporal" or prof.dtype_category == "datetime"
    ]
    lines.append("### Date Columns (semantic_type=temporal or datetime)")
    lines.append(f"- File 1: {date_1 if date_1 else 'none'}")
    lines.append(f"- File 2: {date_2 if date_2 else 'none'}")
    lines.append("")

    return "\n".join(lines)


def has_real_multijoin_strategy(result: JoinKeyScoringResult) -> bool:
    """Return True when the scoring result contains a usable Tier 2+ cascade."""
    strategy = result.cascade_strategy
    if strategy is None or len(strategy.tiers) < 2:
        return False

    primary = strategy.tiers[0]
    primary_incremental = max(
        primary.incremental_coverage_rate_df1,
        primary.incremental_coverage_rate_df2,
    )
    if primary_incremental <= 0.0:
        return False

    return any(
        max(tier.incremental_coverage_rate_df1, tier.incremental_coverage_rate_df2) > 0.0
        for tier in strategy.tiers[1:]
    )


def format_hints(result: JoinKeyScoringResult) -> str:
    """Format scoring results as prompt hints for the recon agent."""
    if not result.candidates:
        return ""

    if has_real_multijoin_strategy(result):
        return _format_cascade_hints(result)

    return _format_flat_hints(result)


def format_multijoin_plan(result: JoinKeyScoringResult) -> str:
    """Format a real multi-tier cascade as an authoritative execution plan."""
    strategy = result.cascade_strategy
    if strategy is None or not has_real_multijoin_strategy(result):
        return ""

    lines = [
        "## Multi-Join Execution Plan",
        "Treat this tiered join plan as authoritative unless validation proves it cannot run.",
        "Execute tiers sequentially. First-tier-wins: once a row is matched in a higher tier, do not rematch it in a lower tier.",
        "Apply Tier 2+ only on rows unmatched after earlier tiers.",
        "",
        (
            f"Planned cascade: {len(strategy.tiers)} tiers "
            f"(estimated cumulative coverage: "
            f"File 1 {strategy.predicted_coverage_rate_df1 * 100:.1f}%, "
            f"File 2 {strategy.predicted_coverage_rate_df2 * 100:.1f}%)"
        ),
        "",
    ]

    for tier in strategy.tiers:
        lines.extend(_format_tier(tier))
        lines.append("")

    if strategy.warnings:
        lines.append("Plan warnings:")
        for warning in strategy.warnings:
            lines.append(f"  - {warning}")

    return "\n".join(lines).rstrip()


def format_plan(result: JoinKeyScoringResult) -> dict[str, Any]:
    """Serialize a real multi-tier cascade into a machine-readable payload."""
    if not result.candidates or not has_real_multijoin_strategy(result):
        return {}

    strategy = result.cascade_strategy
    assert strategy is not None
    return {
        "kind": "cascade",
        "tier_count": len(strategy.tiers),
        "predicted_coverage_rate_df1": strategy.predicted_coverage_rate_df1,
        "predicted_coverage_rate_df2": strategy.predicted_coverage_rate_df2,
        "predicted_orphan_rate_df1": strategy.predicted_orphan_rate_df1,
        "predicted_orphan_rate_df2": strategy.predicted_orphan_rate_df2,
        "warnings": list(strategy.warnings),
        "tiers": [
            {
                "tier": tier.tier,
                "role": tier.role,
                "df1_columns": list(tier.df1_columns),
                "df2_columns": list(tier.df2_columns),
                "match_mode": tier.match_mode,
                "source": tier.source,
                "confidence": tier.confidence,
                "recommendation": tier.recommendation,
                "relationship_type": tier.relationship_type,
                "target_description": tier.target_description,
                "target_rows_df1": tier.target_rows_df1,
                "target_rows_df2": tier.target_rows_df2,
                "eligible_rows_df1": tier.eligible_rows_df1,
                "eligible_rows_df2": tier.eligible_rows_df2,
                "coverable_rows_df1": tier.coverable_rows_df1,
                "coverable_rows_df2": tier.coverable_rows_df2,
                "incremental_coverage_rate_df1": tier.incremental_coverage_rate_df1,
                "incremental_coverage_rate_df2": tier.incremental_coverage_rate_df2,
                "cumulative_coverage_rate_df1": tier.cumulative_coverage_rate_df1,
                "cumulative_coverage_rate_df2": tier.cumulative_coverage_rate_df2,
                "null_gap_rate_df1": tier.null_gap_rate_df1,
                "null_gap_rate_df2": tier.null_gap_rate_df2,
                "warnings": list(tier.warnings),
            }
            for tier in strategy.tiers
        ],
    }


def _format_flat_hints(result: JoinKeyScoringResult) -> str:
    lines = [
        "## Join Key Analysis (Statistical Pre-Screening)",
        "These are HINTS. Verify and override if better keys exist.",
        "",
    ]

    for i, candidate in enumerate(result.candidates[:5], 1):
        lines.append(_format_candidate(i, candidate))
        lines.append("")

    return "\n".join(lines)


def _format_cascade_hints(result: JoinKeyScoringResult) -> str:
    strategy = result.cascade_strategy
    if strategy is None or not strategy.tiers:
        return _format_flat_hints(result)

    lines = [
        "## Join Key Analysis (Cascaded Strategy)",
        "These are HINTS. Verify and override if a better strategy exists.",
        "",
        (
            f"Strategy: {len(strategy.tiers)}-tier cascade "
            f"(estimated cumulative coverage: "
            f"File 1 {strategy.predicted_coverage_rate_df1 * 100:.1f}%, "
            f"File 2 {strategy.predicted_coverage_rate_df2 * 100:.1f}%)"
        ),
        (
            f"Estimated orphan rates: "
            f"File 1 {strategy.predicted_orphan_rate_df1 * 100:.1f}%, "
            f"File 2 {strategy.predicted_orphan_rate_df2 * 100:.1f}%"
        ),
        "",
    ]

    for tier in strategy.tiers:
        lines.extend(_format_tier(tier))
        lines.append("")

    if strategy.warnings:
        lines.append("Strategy warnings:")
        for warning in strategy.warnings:
            lines.append(f"  - {warning}")
        lines.append("")

    tier_signatures = {(tuple(t.df1_columns), tuple(t.df2_columns)) for t in strategy.tiers}
    additional = [
        c
        for c in result.candidates
        if (tuple(c.df1_columns), tuple(c.df2_columns)) not in tier_signatures
    ][:3]

    if additional:
        lines.append("Additional candidates (for override):")
        lines.append("")
        for i, candidate in enumerate(additional, 1):
            lines.append(_format_candidate(i, candidate))
            lines.append("")

    return "\n".join(lines).rstrip()


def _format_tier(tier: CascadedJoinTier) -> list[str]:
    label = tier.recommendation.upper()
    role = "Primary" if tier.role == "primary" else "Fallback"
    parts = [
        f"Tier {tier.tier} — {role} (confidence: {tier.confidence:.2f} - {label}):",
        f"  Key: {_format_key_mapping(tier)}",
        (
            f"  Targets: {tier.target_description or 'unmatched pool entering tier'} "
            f"(File 1 {tier.target_rows_df1} rows, File 2 {tier.target_rows_df2} rows)"
        ),
        (
            f"  Expected incremental coverage: "
            f"File 1 {tier.incremental_coverage_rate_df1 * 100:.1f}%, "
            f"File 2 {tier.incremental_coverage_rate_df2 * 100:.1f}%"
        ),
        (
            f"  Expected cumulative coverage: "
            f"File 1 {tier.cumulative_coverage_rate_df1 * 100:.1f}%, "
            f"File 2 {tier.cumulative_coverage_rate_df2 * 100:.1f}%"
        ),
        (
            f"  Null gap rates: "
            f"File 1 {tier.null_gap_rate_df1 * 100:.1f}%, "
            f"File 2 {tier.null_gap_rate_df2 * 100:.1f}%"
        ),
    ]

    parts.append(f"  Match mode: {tier.match_mode}")
    if tier.source != "ranked_candidate":
        parts.append(f"  Source: {tier.source.replace('_', ' ')}")
    if tier.relationship_type != "unknown":
        parts.append(f"  Relationship: {tier.relationship_type}")
    if tier.transforms_needed:
        parts.append(f"  Transforms: {', '.join(tier.transforms_needed)}")
    if tier.warnings:
        parts.append(f"  Warnings: {'; '.join(tier.warnings)}")

    return parts


def _format_key_mapping(tier: CascadedJoinTier) -> str:
    if len(tier.df1_columns) == 1 and len(tier.df2_columns) == 1:
        return f'File 1 "{tier.df1_columns[0]}" <-> File 2 "{tier.df2_columns[0]}"'

    cols1 = ", ".join(f'"{c}"' for c in tier.df1_columns)
    cols2 = ", ".join(f'"{c}"' for c in tier.df2_columns)
    return f"File 1 ({cols1}) <-> File 2 ({cols2})"


def _format_candidate(rank: int, candidate: ScoredJoinKeyCandidate) -> str:
    label = candidate.recommendation.upper()
    margin_str = f", margin: {candidate.confidence_margin:.2f}" if candidate.confidence_margin > 0 else ""
    composite_str = ", COMPOSITE" if candidate.is_composite else ""
    mode_str = "" if candidate.match_mode == "exact" else f", mode: {candidate.match_mode}"
    parts = [
        f"Candidate {rank} (confidence: {candidate.confidence:.2f} - {label}{margin_str}{composite_str}{mode_str}):",
    ]

    if candidate.is_composite:
        cols1 = ", ".join(f'"{c}"' for c in candidate.df1_columns)
        cols2 = ", ".join(f'"{c}"' for c in candidate.df2_columns)
        parts.append(f'  File 1: ({cols1}) <-> File 2: ({cols2})')
    else:
        parts.append(f'  File 1: "{candidate.df1_columns[0]}" <-> File 2: "{candidate.df2_columns[0]}"')

    if candidate.relationship_type != "unknown":
        rel_detail = ""
        if candidate.trial_join_metrics:
            m = candidate.trial_join_metrics
            if candidate.relationship_type == "1:1":
                rel_detail = f" ({m.one_to_one_ratio * 100:.0f}% exact match)"
            else:
                rel_detail = f" (explosion ratio: {m.explosion_ratio:.1f})"
        parts.append(f"  Relationship: {candidate.relationship_type}{rel_detail}")

    if candidate.trial_join_metrics:
        m = candidate.trial_join_metrics
        parts.append(
            f"  Trial join: {m.match_rate * 100:.0f}% key match rate, "
            f"{m.min_side_coverage * 100:.0f}% min row coverage, "
            f"{m.unmatched_pct * 100:.0f}% unmatched"
            f"{', no duplicate explosion' if m.explosion_ratio <= 1.1 else f', explosion ratio {m.explosion_ratio:.1f}'}"
        )

    if candidate.transforms_needed:
        parts.append(f"  Transforms needed: {', '.join(candidate.transforms_needed)}")

    if candidate.signals:
        sig_strs = [
            f"{s.signal_name.split('_')[0]}={s.raw_score:.2f}"
            for s in sorted(candidate.signals, key=lambda s: s.weighted_score, reverse=True)[:5]
        ]
        parts.append(f"  Signals: {', '.join(sig_strs)}")

    return "\n".join(parts)
