"""Phase 3: Composite key discovery for join key scoring."""

from __future__ import annotations

from itertools import combinations
from typing import Dict, List, Tuple

import pandas as pd

from .models import ColumnProfile, ScoredJoinKeyCandidate, SignalBreakdown
from .trial_join import (
    CanonicalKeyCache,
    build_canonical_key_series,
    classify_relationship,
    trial_join,
)


def discover_composites(
    top_singles: List[ScoredJoinKeyCandidate],
    df1: pd.DataFrame,
    df2: pd.DataFrame,
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
    *,
    canonical_key_cache: CanonicalKeyCache | None = None,
) -> List[ScoredJoinKeyCandidate]:
    """Discover composite (multi-column) join key candidates.

    Triggered only if max single-pair score < 0.75.

    Args:
        top_singles: Top-5 single-column candidates.
        df1: First DataFrame.
        df2: Second DataFrame.
        profiles_1: Column profiles for df1.
        profiles_2: Column profiles for df2.

    Returns:
        List of composite candidates that score higher than their constituents.
    """
    if not top_singles:
        return []

    # Take top 5 for efficiency
    candidates = top_singles[:5]
    best_single_score = candidates[0].confidence if candidates else 0.0

    # Build 2-column composite pairs from non-overlapping source/target columns
    composites: List[ScoredJoinKeyCandidate] = []

    for pair in combinations(range(len(candidates)), 2):
        c1, c2 = candidates[pair[0]], candidates[pair[1]]

        # Skip if columns overlap
        if set(c1.df1_columns) & set(c2.df1_columns):
            continue
        if set(c1.df2_columns) & set(c2.df2_columns):
            continue

        # Build composite columns
        df1_cols = c1.df1_columns + c2.df1_columns
        df2_cols = c1.df2_columns + c2.df2_columns

        # Score composite using tuple-based comparison
        score = _score_composite(
            df1,
            df2,
            df1_cols,
            df2_cols,
            profiles_1=profiles_1,
            profiles_2=profiles_2,
            canonical_key_cache=canonical_key_cache,
        )

        if score > best_single_score:
            # Run trial join for the composite
            metrics = trial_join(
                df1,
                df2,
                df1_cols,
                df2_cols,
                profiles_1=profiles_1,
                profiles_2=profiles_2,
                canonical_key_cache=canonical_key_cache,
            )
            rel_type = classify_relationship(metrics)

            # Final confidence: 85/15 blend
            final_confidence = 0.85 * score + 0.15 * metrics.trial_score

            # Composite-specific semantic and join-quality dampening.
            # This curbs false positives from low-cardinality dimensions and
            # high-explosion many-to-many combinations.
            semantic_factor, aligned_identifier_pairs = _composite_semantic_factor(
                df1_cols, df2_cols, profiles_1, profiles_2
            )

            # When composite proves itself through strong data evidence
            # (high tuple overlap AND high match rate), trust data over
            # uncertain semantic classification (e.g. GTIN barcodes
            # misclassified as measures).
            if score > 0.70 and metrics.match_rate > 0.80:
                semantic_factor = max(semantic_factor, 1.0)

            final_confidence *= semantic_factor

            if metrics.explosion_ratio > 3.0 and metrics.one_to_one_ratio < 0.4:
                if aligned_identifier_pairs > 0 or score > 0.65:
                    explosion_factor = max(
                        0.70, 1.0 - 0.01 * (metrics.explosion_ratio - 3.0)
                    )
                else:
                    explosion_factor = max(
                        0.40, 1.0 - 0.03 * (metrics.explosion_ratio - 3.0)
                    )
                final_confidence *= explosion_factor

            composite = ScoredJoinKeyCandidate(
                df1_columns=df1_cols,
                df2_columns=df2_cols,
                is_composite=True,
                confidence=final_confidence,
                relationship_type=rel_type,
                trial_join_metrics=metrics,
                signals=[
                    SignalBreakdown(
                        signal_name="composite_score",
                        raw_score=score,
                        weight=1.0,
                        weighted_score=score,
                    )
                ],
            )
            composites.append(composite)

    # Sort by confidence descending
    composites.sort(key=lambda c: c.confidence, reverse=True)

    # Beam width 3
    return composites[:3]


def _score_composite(
    df1: pd.DataFrame,
    df2: pd.DataFrame,
    df1_cols: List[str],
    df2_cols: List[str],
    *,
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
    canonical_key_cache: CanonicalKeyCache | None,
) -> float:
    """Score a composite key using tuple-based Jaccard and containment."""
    # Build tuple sets from canonical values
    tuples_1 = _build_tuple_set(
        df1,
        df1_cols,
        side="df1",
        profiles=profiles_1,
        canonical_key_cache=canonical_key_cache,
    )
    tuples_2 = _build_tuple_set(
        df2,
        df2_cols,
        side="df2",
        profiles=profiles_2,
        canonical_key_cache=canonical_key_cache,
    )

    if not tuples_1 or not tuples_2:
        return 0.0

    intersection = len(tuples_1 & tuples_2)
    union = len(tuples_1 | tuples_2)

    jaccard = intersection / union if union > 0 else 0.0
    containment = intersection / min(len(tuples_1), len(tuples_2)) if min(len(tuples_1), len(tuples_2)) > 0 else 0.0

    # Weighted combination favoring containment
    return 0.4 * jaccard + 0.6 * containment


def _composite_semantic_factor(
    df1_cols: List[str],
    df2_cols: List[str],
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
) -> Tuple[float, int]:
    """Compute semantic suitability factor for a composite candidate.

    Returns:
        (semantic_factor, aligned_identifier_pairs)
    """
    types_1 = [profiles_1[c].semantic_type for c in df1_cols if c in profiles_1]
    types_2 = [profiles_2[c].semantic_type for c in df2_cols if c in profiles_2]

    identifier_count_1 = sum(
        1
        for c in df1_cols
        if _is_identifier_col(c, profiles_1.get(c))
    )
    identifier_count_2 = sum(
        1
        for c in df2_cols
        if _is_identifier_col(c, profiles_2.get(c))
    )
    measure_count_1 = sum(
        1
        for c in df1_cols
        if _is_measure_col(c, profiles_1.get(c))
    )
    measure_count_2 = sum(
        1
        for c in df2_cols
        if _is_measure_col(c, profiles_2.get(c))
    )

    aligned_identifier_pairs = 0
    for c1, c2 in zip(df1_cols, df2_cols):
        p1 = profiles_1.get(c1)
        p2 = profiles_2.get(c2)
        if _is_identifier_col(c1, p1) and _is_identifier_col(c2, p2):
            aligned_identifier_pairs += 1

    # Strongly prefer composites that align multiple identifier pairs.
    if aligned_identifier_pairs >= 2:
        return 1.0, aligned_identifier_pairs
    if aligned_identifier_pairs == 1:
        has_measure = (measure_count_1 > 0 or measure_count_2 > 0)
        return (0.80 if has_measure else 0.90), aligned_identifier_pairs

    # Temporal-only composites can be useful but are less reliable.
    if types_1 and types_2 and all(t == "temporal" for t in types_1 + types_2):
        return 0.65, 0

    # Composites without identifiers are weak, especially if they include measures.
    if identifier_count_1 == 0 or identifier_count_2 == 0:
        total_cols = len(df1_cols) + len(df2_cols)
        confident_measure_count = measure_count_1 + measure_count_2
        if confident_measure_count > 0:
            if confident_measure_count >= total_cols:
                # All columns are confident measures → very weak composite
                return 0.45, 0
            # Mixed unknown/measure — moderate penalty; the profiler may be
            # uncertain (e.g. GTIN barcodes classified as numeric measures).
            return 0.60, 0
        return 0.55, 0

    return 0.80, 0


def _is_identifier_col(_col_name: str, profile: ColumnProfile | None) -> bool:
    return (
        profile is not None
        and profile.semantic_type == "identifier"
        and profile.semantic_confidence >= 0.50
    )


def _is_measure_col(_col_name: str, profile: ColumnProfile | None) -> bool:
    return (
        profile is not None
        and profile.semantic_type == "measure"
        and profile.semantic_confidence >= 0.50
    )


def _build_tuple_set(
    df: pd.DataFrame,
    cols: List[str],
    *,
    side: str = "df",
    profiles: Dict[str, ColumnProfile] | None = None,
    canonical_key_cache: CanonicalKeyCache | None = None,
) -> set:
    """Build a set of canonical value tuples from DataFrame columns."""
    null_mask = df[cols].isna().any(axis=1)
    if (~null_mask).sum() == 0:
        return set()
    canonical_cols = [
        build_canonical_key_series(
            df,
            [col],
            profiles=profiles,
            cache=canonical_key_cache,
            side=side,
        ).loc[~null_mask]
        for col in cols
    ]
    arrays = [c.values for c in canonical_cols]
    return set(zip(*arrays))
