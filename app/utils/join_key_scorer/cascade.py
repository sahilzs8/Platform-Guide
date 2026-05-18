"""Cascaded join strategy assembly for multi-pass reconciliation hints."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
import logging
from typing import Dict, List, Optional, Sequence, Set, Tuple

import pandas as pd

from .models import (
    CascadedJoinStrategy,
    CascadedJoinTier,
    ColumnProfile,
    ScoredJoinKeyCandidate,
    SignalBreakdown,
    TrialJoinMetrics,
)
from .profiler import profile_dataframe
from .signals import (
    SubstringArtifactsCache,
    score_pair_profile_only,
    substring_match_profiles,
    substring_match_value_sets,
)
from .trial_join import (
    CanonicalKeyCache,
    build_canonical_key_series,
    classify_relationship,
    trial_join,
)

DEFAULT_NULL_GAP_THRESHOLD = 0.05
DEFAULT_MIN_INCREMENTAL_COVERAGE = 0.03
DEFAULT_MAX_TIERS = 3
DEFAULT_MIN_CONFIDENCE = 0.35
DEFAULT_MIN_GAP_COVERAGE = 0.15
DEFAULT_FALLBACK_POOL_SIZE = 12
DEFAULT_SYNTHESIZED_POOL_SIZE = 5
SEVERE_EXPLOSION_REJECT_THRESHOLD = 5.0
DEFAULT_MATERIAL_SIDE_RATE = 0.03

logger = logging.getLogger(__name__)


@dataclass
class _TierEvaluation:
    candidate: ScoredJoinKeyCandidate
    source: str
    target_description: str
    target_rows_df1: int
    target_rows_df2: int
    eligible_rows_df1: int
    eligible_rows_df2: int
    coverable_rows_df1: int
    coverable_rows_df2: int
    null_gap_rate_df1: float
    null_gap_rate_df2: float
    incremental_coverage_rate_df1: float
    incremental_coverage_rate_df2: float
    gap_coverage_rate_df1: float
    gap_coverage_rate_df2: float
    objective_score: float
    eligible_gap_mask_df1: pd.Series
    eligible_gap_mask_df2: pd.Series
    coverable_gap_mask_df1: pd.Series
    coverable_gap_mask_df2: pd.Series
    null_mask_df1: pd.Series
    null_mask_df2: pd.Series
    trial_metrics: TrialJoinMetrics
    relationship_type: str


@dataclass
class _SeedCandidate:
    candidate: ScoredJoinKeyCandidate
    pair_kind: str
    from_ranked: bool


def build_cascade_strategy(
    df1: pd.DataFrame,
    df2: pd.DataFrame,
    candidates: Sequence[ScoredJoinKeyCandidate],
    *,
    null_gap_threshold: float = DEFAULT_NULL_GAP_THRESHOLD,
    min_incremental_coverage: float = DEFAULT_MIN_INCREMENTAL_COVERAGE,
    max_tiers: int = DEFAULT_MAX_TIERS,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    fallback_pool_size: int = DEFAULT_FALLBACK_POOL_SIZE,
    profiles_1: Dict[str, ColumnProfile] | None = None,
    profiles_2: Dict[str, ColumnProfile] | None = None,
    canonical_key_cache: CanonicalKeyCache | None = None,
    substring_cache: SubstringArtifactsCache | None = None,
) -> Optional[CascadedJoinStrategy]:
    """Assemble an ordered null-gap-aware join cascade."""
    if df1.empty or df2.empty or not candidates:
        return None

    if profiles_1 is None:
        profiles_1 = profile_dataframe(df1)
    if profiles_2 is None:
        profiles_2 = profile_dataframe(df2)

    total_rows_df1 = len(df1)
    total_rows_df2 = len(df2)
    remaining_mask_df1 = pd.Series(True, index=df1.index)
    remaining_mask_df2 = pd.Series(True, index=df2.index)
    strategy_warnings: List[str] = []
    used_signatures: Set[Tuple[Tuple[str, ...], Tuple[str, ...]]] = set()
    tiers: List[CascadedJoinTier] = []
    predicted_coverage_rate_df1 = 0.0
    predicted_coverage_rate_df2 = 0.0

    primary_eval = _evaluate_candidate(
        df1=df1,
        df2=df2,
        candidate=candidates[0],
        gap_mask_df1=remaining_mask_df1,
        gap_mask_df2=remaining_mask_df2,
        total_rows_df1=total_rows_df1,
        total_rows_df2=total_rows_df2,
        source="ranked_candidate",
        target_description="all rows; coverage reflects remaining rows with counterpart keys",
        profiles_1=profiles_1,
        profiles_2=profiles_2,
        canonical_key_cache=canonical_key_cache,
        substring_cache=substring_cache,
    )
    predicted_coverage_rate_df1 += primary_eval.incremental_coverage_rate_df1
    predicted_coverage_rate_df2 += primary_eval.incremental_coverage_rate_df2
    tiers.append(
        _to_tier(
            evaluation=primary_eval,
            tier_index=1,
            role="primary",
            cumulative_coverage_rate_df1=predicted_coverage_rate_df1,
            cumulative_coverage_rate_df2=predicted_coverage_rate_df2,
            warnings=_tier_warnings(primary_eval),
        )
    )
    used_signatures.add(_candidate_signature(candidates[0]))
    logger.debug(
        "Cascade tier 1 candidate=%s target_rows=(%d,%d) eligible=(%d,%d) coverable=(%d,%d) "
        "gap_coverage=(%.3f,%.3f) incremental=(%.3f,%.3f)",
        _candidate_label(primary_eval.candidate),
        primary_eval.target_rows_df1,
        primary_eval.target_rows_df2,
        primary_eval.eligible_rows_df1,
        primary_eval.eligible_rows_df2,
        primary_eval.coverable_rows_df1,
        primary_eval.coverable_rows_df2,
        primary_eval.gap_coverage_rate_df1,
        primary_eval.gap_coverage_rate_df2,
        primary_eval.incremental_coverage_rate_df1,
        primary_eval.incremental_coverage_rate_df2,
    )

    remaining_mask_df1 = remaining_mask_df1 & ~primary_eval.coverable_gap_mask_df1
    remaining_mask_df2 = remaining_mask_df2 & ~primary_eval.coverable_gap_mask_df2
    last_eval = primary_eval

    while len(tiers) < max_tiers:
        prior_null_gap = max(last_eval.null_gap_rate_df1, last_eval.null_gap_rate_df2)
        if prior_null_gap <= null_gap_threshold:
            break
        remaining_gap_rate_df1 = float(remaining_mask_df1.sum()) / total_rows_df1 if total_rows_df1 > 0 else 0.0
        remaining_gap_rate_df2 = float(remaining_mask_df2.sum()) / total_rows_df2 if total_rows_df2 > 0 else 0.0
        if max(remaining_gap_rate_df1, remaining_gap_rate_df2) <= 0.0:
            break

        ranked_pool = [
            candidate
            for candidate in candidates[:fallback_pool_size]
            if _candidate_signature(candidate) not in used_signatures
        ]
        synthesized_pool = _synthesize_gap_fallback_candidates(
            df1=df1,
            df2=df2,
            candidates=candidates,
            used_signatures=used_signatures,
            profiles_1=profiles_1,
            profiles_2=profiles_2,
            gap_mask_df1=remaining_mask_df1,
            gap_mask_df2=remaining_mask_df2,
            max_candidates=DEFAULT_SYNTHESIZED_POOL_SIZE,
            substring_cache=substring_cache,
        )

        best_eval: Optional[_TierEvaluation] = None
        for source, pool in (
            ("ranked_candidate", ranked_pool),
            ("synthesized_gap_fallback", synthesized_pool),
        ):
            for candidate in pool:
                if candidate.confidence < min_confidence:
                    logger.debug(
                        "Cascade reject candidate=%s source=%s reason=low_confidence confidence=%.3f threshold=%.3f",
                        _candidate_label(candidate),
                        source,
                        candidate.confidence,
                        min_confidence,
                    )
                    continue
                evaluation = _evaluate_candidate(
                    df1=df1,
                    df2=df2,
                    candidate=candidate,
                    gap_mask_df1=remaining_mask_df1,
                    gap_mask_df2=remaining_mask_df2,
                    total_rows_df1=total_rows_df1,
                    total_rows_df2=total_rows_df2,
                    source=source,
                    target_description=f"rows unmatched after Tier {len(tiers)}",
                    profiles_1=profiles_1,
                    profiles_2=profiles_2,
                    canonical_key_cache=canonical_key_cache,
                    substring_cache=substring_cache,
                )

                logger.debug(
                    "Cascade evaluate candidate=%s source=%s target_rows=(%d,%d) eligible=(%d,%d) "
                    "coverable=(%d,%d) gap_coverage=(%.3f,%.3f) incremental=(%.3f,%.3f) objective=%.3f",
                    _candidate_label(candidate),
                    source,
                    evaluation.target_rows_df1,
                    evaluation.target_rows_df2,
                    evaluation.eligible_rows_df1,
                    evaluation.eligible_rows_df2,
                    evaluation.coverable_rows_df1,
                    evaluation.coverable_rows_df2,
                    evaluation.gap_coverage_rate_df1,
                    evaluation.gap_coverage_rate_df2,
                    evaluation.incremental_coverage_rate_df1,
                    evaluation.incremental_coverage_rate_df2,
                    evaluation.objective_score,
                )

                min_gap_coverage = _material_min(
                    evaluation.gap_coverage_rate_df1,
                    evaluation.gap_coverage_rate_df2,
                    evaluation.target_rows_df1,
                    total_rows_df1,
                    evaluation.target_rows_df2,
                    total_rows_df2,
                )
                min_incremental = _material_min(
                    evaluation.incremental_coverage_rate_df1,
                    evaluation.incremental_coverage_rate_df2,
                    evaluation.target_rows_df1,
                    total_rows_df1,
                    evaluation.target_rows_df2,
                    total_rows_df2,
                )
                avg_null_correlation = _average_null_fraction(evaluation)

                if min_gap_coverage < DEFAULT_MIN_GAP_COVERAGE:
                    logger.debug(
                        "Cascade reject candidate=%s source=%s reason=low_gap_coverage value=%.3f threshold=%.3f",
                        _candidate_label(candidate),
                        source,
                        min_gap_coverage,
                        DEFAULT_MIN_GAP_COVERAGE,
                    )
                    continue
                if min_incremental < min_incremental_coverage:
                    logger.debug(
                        "Cascade reject candidate=%s source=%s reason=low_incremental_coverage value=%.3f threshold=%.3f",
                        _candidate_label(candidate),
                        source,
                        min_incremental,
                        min_incremental_coverage,
                    )
                    continue
                if avg_null_correlation >= 0.80 and min_gap_coverage <= 0.25:
                    logger.debug(
                        "Cascade reject candidate=%s source=%s reason=high_null_correlation value=%.3f",
                        _candidate_label(candidate),
                        source,
                        avg_null_correlation,
                    )
                    continue
                if (
                    evaluation.trial_metrics.explosion_ratio > SEVERE_EXPLOSION_REJECT_THRESHOLD
                    and evaluation.trial_metrics.one_to_one_ratio < 0.20
                ):
                    logger.debug(
                        "Cascade reject candidate=%s source=%s reason=severe_explosion explosion_ratio=%.3f one_to_one_ratio=%.3f",
                        _candidate_label(candidate),
                        source,
                        evaluation.trial_metrics.explosion_ratio,
                        evaluation.trial_metrics.one_to_one_ratio,
                    )
                    continue

                if best_eval is None or evaluation.objective_score > best_eval.objective_score:
                    best_eval = evaluation

        if best_eval is None:
            strategy_warnings.append(
                "No valid fallback candidate met confidence and gap-coverage thresholds."
            )
            break

        predicted_coverage_rate_df1 += best_eval.incremental_coverage_rate_df1
        predicted_coverage_rate_df2 += best_eval.incremental_coverage_rate_df2
        tiers.append(
            _to_tier(
                evaluation=best_eval,
                tier_index=len(tiers) + 1,
                role="fallback",
                cumulative_coverage_rate_df1=predicted_coverage_rate_df1,
                cumulative_coverage_rate_df2=predicted_coverage_rate_df2,
                warnings=_tier_warnings(best_eval),
            )
        )
        used_signatures.add(_candidate_signature(best_eval.candidate))
        remaining_mask_df1 = remaining_mask_df1 & ~best_eval.coverable_gap_mask_df1
        remaining_mask_df2 = remaining_mask_df2 & ~best_eval.coverable_gap_mask_df2
        last_eval = best_eval
        logger.debug(
            "Cascade selected tier=%d candidate=%s source=%s cumulative=(%.3f,%.3f)",
            len(tiers),
            _candidate_label(best_eval.candidate),
            best_eval.source,
            predicted_coverage_rate_df1,
            predicted_coverage_rate_df2,
        )

    remaining_gap_rate_df1 = float(remaining_mask_df1.sum()) / total_rows_df1 if total_rows_df1 > 0 else 0.0
    remaining_gap_rate_df2 = float(remaining_mask_df2.sum()) / total_rows_df2 if total_rows_df2 > 0 else 0.0
    if max(remaining_gap_rate_df1, remaining_gap_rate_df2) > null_gap_threshold:
        strategy_warnings.append("Significant uncovered rows remain after cascade assembly.")

    logger.debug(
        "Cascade complete tiers=%d predicted_coverage=(%.3f,%.3f) remaining=(%.3f,%.3f) warnings=%s",
        len(tiers),
        predicted_coverage_rate_df1,
        predicted_coverage_rate_df2,
        remaining_gap_rate_df1,
        remaining_gap_rate_df2,
        strategy_warnings,
    )

    return CascadedJoinStrategy(
        tiers=tiers,
        max_tiers=max_tiers,
        null_gap_threshold=null_gap_threshold,
        min_incremental_coverage=min_incremental_coverage,
        min_confidence=min_confidence,
        predicted_coverage_rate_df1=predicted_coverage_rate_df1,
        predicted_coverage_rate_df2=predicted_coverage_rate_df2,
        predicted_orphan_rate_df1=remaining_gap_rate_df1,
        predicted_orphan_rate_df2=remaining_gap_rate_df2,
        warnings=strategy_warnings,
    )


def _evaluate_candidate(
    *,
    df1: pd.DataFrame,
    df2: pd.DataFrame,
    candidate: ScoredJoinKeyCandidate,
    gap_mask_df1: pd.Series,
    gap_mask_df2: pd.Series,
    total_rows_df1: int,
    total_rows_df2: int,
    source: str,
    target_description: str,
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
    canonical_key_cache: CanonicalKeyCache | None,
    substring_cache: SubstringArtifactsCache | None,
) -> _TierEvaluation:
    key_series_df1 = build_canonical_key_series(
        df1,
        candidate.df1_columns,
        profiles=profiles_1,
        cache=canonical_key_cache,
        side="df1",
    )
    key_series_df2 = build_canonical_key_series(
        df2,
        candidate.df2_columns,
        profiles=profiles_2,
        cache=canonical_key_cache,
        side="df2",
    )

    target_rows_df1 = int(gap_mask_df1.sum())
    target_rows_df2 = int(gap_mask_df2.sum())
    eligible_gap_mask_df1 = gap_mask_df1 & key_series_df1.notna()
    eligible_gap_mask_df2 = gap_mask_df2 & key_series_df2.notna()
    eligible_rows_df1 = int(eligible_gap_mask_df1.sum())
    eligible_rows_df2 = int(eligible_gap_mask_df2.sum())
    cached_matched_values_df1: set[str] | None = None
    cached_matched_values_df2: set[str] | None = None
    if (
        substring_cache is not None
        and candidate.match_mode == "substring"
        and len(candidate.df1_columns) == 1
        and len(candidate.df2_columns) == 1
        and bool(gap_mask_df1.all())
        and bool(gap_mask_df2.all())
    ):
        profile_1 = profiles_1.get(candidate.df1_columns[0])
        profile_2 = profiles_2.get(candidate.df2_columns[0])
        if profile_1 is not None and profile_2 is not None:
            cached_matched_values_df1, cached_matched_values_df2, _, _ = substring_match_profiles(
                profile_1,
                profile_2,
                cache=substring_cache,
            )

    coverable_gap_mask_df1, coverable_gap_mask_df2 = _coverable_masks_for_candidate(
        candidate=candidate,
        key_series_df1=key_series_df1,
        key_series_df2=key_series_df2,
        eligible_gap_mask_df1=eligible_gap_mask_df1,
        eligible_gap_mask_df2=eligible_gap_mask_df2,
        matched_values_df1=cached_matched_values_df1,
        matched_values_df2=cached_matched_values_df2,
    )
    coverable_rows_df1 = int(coverable_gap_mask_df1.sum())
    coverable_rows_df2 = int(coverable_gap_mask_df2.sum())

    null_mask_df1 = gap_mask_df1 & key_series_df1.isna()
    null_mask_df2 = gap_mask_df2 & key_series_df2.isna()

    gap_coverage_rate_df1 = coverable_rows_df1 / target_rows_df1 if target_rows_df1 > 0 else 0.0
    gap_coverage_rate_df2 = coverable_rows_df2 / target_rows_df2 if target_rows_df2 > 0 else 0.0
    null_gap_rate_df1 = (target_rows_df1 - eligible_rows_df1) / total_rows_df1 if total_rows_df1 > 0 else 0.0
    null_gap_rate_df2 = (target_rows_df2 - eligible_rows_df2) / total_rows_df2 if total_rows_df2 > 0 else 0.0
    incremental_coverage_rate_df1 = coverable_rows_df1 / total_rows_df1 if total_rows_df1 > 0 else 0.0
    incremental_coverage_rate_df2 = coverable_rows_df2 / total_rows_df2 if total_rows_df2 > 0 else 0.0

    trial_metrics, relationship_type = _trial_metrics_for_candidate(
        df1=df1,
        df2=df2,
        candidate=candidate,
        key_series_df1=key_series_df1,
        key_series_df2=key_series_df2,
        gap_mask_df1=gap_mask_df1,
        gap_mask_df2=gap_mask_df2,
        eligible_gap_mask_df1=eligible_gap_mask_df1,
        eligible_gap_mask_df2=eligible_gap_mask_df2,
        profiles_1=profiles_1,
        profiles_2=profiles_2,
        canonical_key_cache=canonical_key_cache,
    )
    objective_score = (
        0.55 * _material_weighted_average(
            gap_coverage_rate_df1,
            gap_coverage_rate_df2,
            target_rows_df1,
            total_rows_df1,
            target_rows_df2,
            total_rows_df2,
        )
        + 0.25 * float(candidate.confidence)
        + 0.20 * float(trial_metrics.trial_score)
    )

    return _TierEvaluation(
        candidate=candidate,
        source=source,
        target_description=target_description,
        target_rows_df1=target_rows_df1,
        target_rows_df2=target_rows_df2,
        eligible_rows_df1=eligible_rows_df1,
        eligible_rows_df2=eligible_rows_df2,
        coverable_rows_df1=coverable_rows_df1,
        coverable_rows_df2=coverable_rows_df2,
        null_gap_rate_df1=null_gap_rate_df1,
        null_gap_rate_df2=null_gap_rate_df2,
        incremental_coverage_rate_df1=incremental_coverage_rate_df1,
        incremental_coverage_rate_df2=incremental_coverage_rate_df2,
        gap_coverage_rate_df1=gap_coverage_rate_df1,
        gap_coverage_rate_df2=gap_coverage_rate_df2,
        objective_score=objective_score,
        eligible_gap_mask_df1=eligible_gap_mask_df1,
        eligible_gap_mask_df2=eligible_gap_mask_df2,
        coverable_gap_mask_df1=coverable_gap_mask_df1,
        coverable_gap_mask_df2=coverable_gap_mask_df2,
        null_mask_df1=null_mask_df1,
        null_mask_df2=null_mask_df2,
        trial_metrics=trial_metrics,
        relationship_type=relationship_type,
    )


def _to_tier(
    *,
    evaluation: _TierEvaluation,
    tier_index: int,
    role: str,
    cumulative_coverage_rate_df1: float,
    cumulative_coverage_rate_df2: float,
    warnings: List[str],
) -> CascadedJoinTier:
    candidate = evaluation.candidate
    return CascadedJoinTier(
        tier=tier_index,
        role=role,
        df1_columns=list(candidate.df1_columns),
        df2_columns=list(candidate.df2_columns),
        confidence=float(candidate.confidence),
        recommendation=candidate.recommendation,
        relationship_type=evaluation.relationship_type,
        match_mode=candidate.match_mode,
        source=evaluation.source,
        target_description=evaluation.target_description,
        transforms_needed=list(candidate.transforms_needed),
        target_rows_df1=evaluation.target_rows_df1,
        target_rows_df2=evaluation.target_rows_df2,
        eligible_rows_df1=evaluation.eligible_rows_df1,
        eligible_rows_df2=evaluation.eligible_rows_df2,
        coverable_rows_df1=evaluation.coverable_rows_df1,
        coverable_rows_df2=evaluation.coverable_rows_df2,
        null_gap_rate_df1=evaluation.null_gap_rate_df1,
        null_gap_rate_df2=evaluation.null_gap_rate_df2,
        incremental_coverage_rate_df1=evaluation.incremental_coverage_rate_df1,
        incremental_coverage_rate_df2=evaluation.incremental_coverage_rate_df2,
        cumulative_coverage_rate_df1=cumulative_coverage_rate_df1,
        cumulative_coverage_rate_df2=cumulative_coverage_rate_df2,
        warnings=warnings,
    )


def _trial_metrics_for_candidate(
    *,
    df1: pd.DataFrame,
    df2: pd.DataFrame,
    candidate: ScoredJoinKeyCandidate,
    key_series_df1: pd.Series,
    key_series_df2: pd.Series,
    gap_mask_df1: pd.Series,
    gap_mask_df2: pd.Series,
    eligible_gap_mask_df1: pd.Series,
    eligible_gap_mask_df2: pd.Series,
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
    canonical_key_cache: CanonicalKeyCache | None,
) -> tuple[TrialJoinMetrics, str]:
    if candidate.match_mode == "substring":
        metrics = candidate.trial_join_metrics or TrialJoinMetrics()
        relationship_type = candidate.relationship_type if candidate.relationship_type != "unknown" else "unknown"
        return metrics, relationship_type

    left_mask = eligible_gap_mask_df1 if int(gap_mask_df1.sum()) > 0 else key_series_df1.notna()
    right_mask = eligible_gap_mask_df2 if int(gap_mask_df2.sum()) > 0 else key_series_df2.notna()
    if int(left_mask.sum()) == 0 or int(right_mask.sum()) == 0:
        return TrialJoinMetrics(), "unknown"

    metrics = trial_join(
        df1=df1.loc[left_mask],
        df2=df2.loc[right_mask],
        df1_cols=candidate.df1_columns,
        df2_cols=candidate.df2_columns,
        profiles_1=profiles_1,
        profiles_2=profiles_2,
        canonical_key_cache=canonical_key_cache,
        key_series_df1=key_series_df1.loc[left_mask],
        key_series_df2=key_series_df2.loc[right_mask],
    )
    return metrics, classify_relationship(metrics)


def _tier_warnings(evaluation: _TierEvaluation) -> List[str]:
    warnings: List[str] = []
    explosion_ratio = evaluation.trial_metrics.explosion_ratio
    if evaluation.candidate.trial_join_metrics is not None:
        explosion_ratio = max(
            explosion_ratio,
            float(evaluation.candidate.trial_join_metrics.explosion_ratio),
        )
    if explosion_ratio > 2.0:
        warnings.append(
            f"High join explosion risk (explosion ratio {explosion_ratio:.2f})."
        )
    if evaluation.candidate.match_mode == "substring":
        warnings.append(
            "Substring-backed key; coverage reflects remaining-row coverage estimates and exact trial metrics may understate match quality."
        )
    if evaluation.source == "synthesized_gap_fallback":
        warnings.append("Synthesized fallback composite from gap-subset analysis.")
    return warnings


def _synthesize_gap_fallback_candidates(
    *,
    df1: pd.DataFrame,
    df2: pd.DataFrame,
    candidates: Sequence[ScoredJoinKeyCandidate],
    used_signatures: Set[Tuple[Tuple[str, ...], Tuple[str, ...]]],
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
    gap_mask_df1: pd.Series,
    gap_mask_df2: pd.Series,
    max_candidates: int,
    substring_cache: SubstringArtifactsCache | None,
) -> list[ScoredJoinKeyCandidate]:
    ranked_singles: list[ScoredJoinKeyCandidate] = []
    for candidate in candidates:
        if candidate.is_composite or _candidate_signature(candidate) in used_signatures:
            continue
        if len(candidate.df1_columns) != 1 or len(candidate.df2_columns) != 1:
            continue
        profile1 = profiles_1.get(candidate.df1_columns[0])
        profile2 = profiles_2.get(candidate.df2_columns[0])
        if profile1 is None or profile2 is None:
            continue
        if not _single_pair_allowed(profile1, profile2):
            continue
        ranked_singles.append(candidate)
        if len(ranked_singles) >= 8:
            break

    selected_cols_df1 = {candidate.df1_columns[0] for candidate in ranked_singles}
    selected_cols_df2 = {candidate.df2_columns[0] for candidate in ranked_singles}
    selected_cols_df1.update(_top_gap_columns(df1, profiles_1, gap_mask_df1, limit=4))
    selected_cols_df2.update(_top_gap_columns(df2, profiles_2, gap_mask_df2, limit=4))
    # Small hedge: always consider at least a couple of measure-like columns
    # on the gap subset so (temporal, measure) composites (e.g. date+amount)
    # can be synthesized even when identifiers dominate the top-gap heuristic.
    selected_cols_df1.update(_top_gap_measure_columns(df1, profiles_1, gap_mask_df1, limit=3))
    selected_cols_df2.update(_top_gap_measure_columns(df2, profiles_2, gap_mask_df2, limit=3))

    ranked_signatures = {_candidate_signature(candidate) for candidate in ranked_singles}
    seeds: List[_SeedCandidate] = []
    for candidate in ranked_singles:
        seeds.append(
            _SeedCandidate(
                candidate=_copy_candidate(candidate),
                pair_kind=_pair_kind(profiles_1.get(candidate.df1_columns[0]), profiles_2.get(candidate.df2_columns[0])),
                from_ranked=True,
            )
        )

    for col1 in selected_cols_df1:
        for col2 in selected_cols_df2:
            signature = ((col1,), (col2,))
            if signature in used_signatures or signature in ranked_signatures:
                continue
            profile1 = profiles_1.get(col1)
            profile2 = profiles_2.get(col2)
            if profile1 is None or profile2 is None:
                continue
            if not _single_pair_allowed(profile1, profile2):
                continue

            score, breakdowns = score_pair_profile_only(
                profile1,
                profile2,
                substring_cache=substring_cache,
            )
            if score < 0.25:
                continue

            seeds.append(
                _SeedCandidate(
                    candidate=ScoredJoinKeyCandidate(
                        df1_columns=[col1],
                        df2_columns=[col2],
                        confidence=score,
                        signals=breakdowns,
                        match_mode="exact",
                    ),
                    pair_kind=_pair_kind(profile1, profile2),
                    from_ranked=False,
                )
            )

    seeds.sort(key=lambda seed: seed.candidate.confidence, reverse=True)
    seeds = seeds[:20]

    synthesized: List[Tuple[int, float, ScoredJoinKeyCandidate]] = []
    seen_signatures: Set[Tuple[Tuple[str, ...], Tuple[str, ...]]] = set()
    for seed_a, seed_b in combinations(seeds, 2):
        candidate_a = seed_a.candidate
        candidate_b = seed_b.candidate
        if set(candidate_a.df1_columns) & set(candidate_b.df1_columns):
            continue
        if set(candidate_a.df2_columns) & set(candidate_b.df2_columns):
            continue

        priority = _composite_priority(seed_a.pair_kind, seed_b.pair_kind, seed_a.from_ranked or seed_b.from_ranked)
        if priority is None:
            continue

        df1_cols = candidate_a.df1_columns + candidate_b.df1_columns
        df2_cols = candidate_a.df2_columns + candidate_b.df2_columns
        signature = (tuple(df1_cols), tuple(df2_cols))
        if signature in used_signatures or signature in seen_signatures:
            continue
        seen_signatures.add(signature)

        confidence = (candidate_a.confidence + candidate_b.confidence) / 2.0
        synthesized.append(
            (
                priority,
                confidence,
                ScoredJoinKeyCandidate(
                    df1_columns=df1_cols,
                    df2_columns=df2_cols,
                    is_composite=True,
                    confidence=confidence,
                    match_mode="exact",
                    signals=[
                        SignalBreakdown(
                            signal_name="gap_fallback_seed_confidence",
                            raw_score=confidence,
                            weight=0.0,
                            weighted_score=0.0,
                        )
                    ],
                ),
            )
        )

    synthesized.sort(key=lambda item: (item[0], -item[1]))
    return [candidate for _, _, candidate in synthesized[:max_candidates]]


def _top_gap_columns(
    df: pd.DataFrame,
    profiles: Dict[str, ColumnProfile],
    gap_mask: pd.Series,
    *,
    limit: int,
) -> list[str]:
    gap_count = int(gap_mask.sum())
    scored: List[Tuple[float, float, float, float, str]] = []
    for col in df.columns:
        profile = profiles.get(col)
        if profile is None:
            continue
        if profile.semantic_type == "dimension":
            continue
        if gap_count > 0:
            coverage = float((gap_mask & df[col].notna()).sum()) / gap_count
        else:
            coverage = float(df[col].notna().mean())
        semantic_priority = {
            "identifier": 1.0,
            "temporal": 0.9,
            "measure": 0.8,
            "unknown": 0.4,
        }.get(profile.semantic_type, 0.0)
        quality = _gap_column_quality(profile)
        composite_score = 0.55 * coverage + 0.25 * semantic_priority + 0.20 * quality
        scored.append((composite_score, coverage, semantic_priority, quality, str(col)))

    scored.sort(key=lambda item: (item[0], item[1], item[2], item[3]), reverse=True)
    return [col for _, coverage, _, _, col in scored if coverage > 0.0][:limit]


def _top_gap_measure_columns(
    df: pd.DataFrame,
    profiles: Dict[str, ColumnProfile],
    gap_mask: pd.Series,
    *,
    limit: int,
) -> list[str]:
    """Select a few measure-like columns that are present on the remaining gap.

    This is intentionally small to avoid making the cascade amount-driven; it
    exists to keep (temporal, measure) synthesized fallbacks viable.
    """
    gap_count = int(gap_mask.sum())
    scored: List[Tuple[float, float, float, str]] = []
    for col in df.columns:
        profile = profiles.get(col)
        if profile is None:
            continue
        if _semantic_bucket(profile) != "measure":
            continue
        if gap_count > 0:
            coverage = float((gap_mask & df[col].notna()).sum()) / gap_count
        else:
            coverage = float(df[col].notna().mean())
        if coverage <= 0.0:
            continue
        quality = _gap_column_quality(profile)
        # Favor present-on-gap columns, then reasonable measure quality.
        score = 0.75 * coverage + 0.25 * quality
        scored.append((score, coverage, quality, str(col)))

    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [col for _, _, _, col in scored][:limit]


def _gap_column_quality(profile: ColumnProfile) -> float:
    if profile.semantic_type == "identifier":
        return float(profile.uniqueness_ratio)
    if profile.semantic_type == "measure":
        # Fallback amounts are usually transaction-sized values, not
        # cumulative balances that approach row-level uniqueness.
        return max(0.0, 1.0 - min(1.0, abs(profile.uniqueness_ratio - 0.5) * 2.0))
    if profile.semantic_type == "temporal":
        return max(0.0, 1.0 - min(1.0, abs(profile.uniqueness_ratio - 0.15) * 2.0))
    return float(min(profile.uniqueness_ratio, 1.0))


def _copy_candidate(candidate: ScoredJoinKeyCandidate) -> ScoredJoinKeyCandidate:
    return ScoredJoinKeyCandidate(
        df1_columns=list(candidate.df1_columns),
        df2_columns=list(candidate.df2_columns),
        is_composite=candidate.is_composite,
        confidence=float(candidate.confidence),
        recommendation=candidate.recommendation,
        relationship_type=candidate.relationship_type,
        match_mode=candidate.match_mode,
        confidence_margin=candidate.confidence_margin,
        signals=list(candidate.signals),
        trial_join_metrics=candidate.trial_join_metrics,
        transforms_needed=list(candidate.transforms_needed),
    )


def _pair_kind(profile_1: ColumnProfile | None, profile_2: ColumnProfile | None) -> str:
    bucket_1 = _semantic_bucket(profile_1)
    bucket_2 = _semantic_bucket(profile_2)
    if bucket_1 == bucket_2:
        return bucket_1
    return "mixed"


def _single_pair_allowed(profile_1: ColumnProfile, profile_2: ColumnProfile) -> bool:
    bucket_1 = _semantic_bucket(profile_1)
    bucket_2 = _semantic_bucket(profile_2)
    if bucket_1 == bucket_2 and bucket_1 != "mixed":
        return True
    return profile_1.dtype_category == profile_2.dtype_category and profile_1.uniqueness_ratio > 0.40 and profile_2.uniqueness_ratio > 0.40


def _semantic_bucket(profile: ColumnProfile | None) -> str:
    if profile is None:
        return "mixed"
    if profile.semantic_type == "temporal":
        return "temporal"
    if profile.semantic_type == "identifier":
        return "identifier"
    if profile.semantic_type == "measure" or profile.numeric_parse_rate > 0.95 or profile.dtype_category == "numeric":
        return "measure"
    return "mixed"


def _composite_priority(kind_a: str, kind_b: str, has_ranked_seed: bool) -> int | None:
    pair = frozenset({kind_a, kind_b})
    if pair == frozenset({"temporal", "measure"}):
        return 0
    if pair == frozenset({"identifier", "temporal"}):
        return 1
    if pair == frozenset({"identifier", "measure"}):
        return 2
    if kind_a == kind_b == "measure" and not has_ranked_seed:
        return None
    if kind_a == kind_b == "temporal" and not has_ranked_seed:
        return None
    return 3


def _candidate_signature(candidate: ScoredJoinKeyCandidate) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    return (tuple(candidate.df1_columns), tuple(candidate.df2_columns))


def _candidate_label(candidate: ScoredJoinKeyCandidate) -> str:
    return f"{' + '.join(candidate.df1_columns)} <-> {' + '.join(candidate.df2_columns)}"


def _coverable_masks_for_candidate(
    *,
    candidate: ScoredJoinKeyCandidate,
    key_series_df1: pd.Series,
    key_series_df2: pd.Series,
    eligible_gap_mask_df1: pd.Series,
    eligible_gap_mask_df2: pd.Series,
    matched_values_df1: set[str] | None = None,
    matched_values_df2: set[str] | None = None,
) -> tuple[pd.Series, pd.Series]:
    false_df1 = pd.Series(False, index=key_series_df1.index)
    false_df2 = pd.Series(False, index=key_series_df2.index)
    if int(eligible_gap_mask_df1.sum()) == 0 or int(eligible_gap_mask_df2.sum()) == 0:
        return false_df1, false_df2

    if candidate.match_mode == "substring":
        if matched_values_df1 is not None and matched_values_df2 is not None:
            return (
                eligible_gap_mask_df1 & key_series_df1.isin(matched_values_df1),
                eligible_gap_mask_df2 & key_series_df2.isin(matched_values_df2),
            )
        unique_values_df1 = (
            key_series_df1.loc[eligible_gap_mask_df1]
            .dropna()
            .astype(str)
            .drop_duplicates()
            .tolist()
        )
        unique_values_df2 = (
            key_series_df2.loc[eligible_gap_mask_df2]
            .dropna()
            .astype(str)
            .drop_duplicates()
            .tolist()
        )
        matched_values_df1, matched_values_df2, _, _ = substring_match_value_sets(
            unique_values_df1,
            unique_values_df2,
        )
        if not matched_values_df1 or not matched_values_df2:
            return false_df1, false_df2
        return (
            eligible_gap_mask_df1 & key_series_df1.isin(matched_values_df1),
            eligible_gap_mask_df2 & key_series_df2.isin(matched_values_df2),
        )

    left_keys = set(key_series_df1.loc[eligible_gap_mask_df1].dropna().astype(str))
    right_keys = set(key_series_df2.loc[eligible_gap_mask_df2].dropna().astype(str))
    shared_keys = left_keys & right_keys
    if not shared_keys:
        return false_df1, false_df2
    return (
        eligible_gap_mask_df1 & key_series_df1.isin(shared_keys),
        eligible_gap_mask_df2 & key_series_df2.isin(shared_keys),
    )


def _material_side_weight(target_rows: int, total_rows: int) -> float:
    if total_rows <= 0:
        return 0.0
    rate = float(target_rows) / float(total_rows)
    if rate < DEFAULT_MATERIAL_SIDE_RATE:
        return 0.0
    return rate


def _material_min(
    value_df1: float,
    value_df2: float,
    target_rows_df1: int,
    total_rows_df1: int,
    target_rows_df2: int,
    total_rows_df2: int,
) -> float:
    active_values = []
    if _material_side_weight(target_rows_df1, total_rows_df1) > 0.0:
        active_values.append(value_df1)
    if _material_side_weight(target_rows_df2, total_rows_df2) > 0.0:
        active_values.append(value_df2)
    return min(active_values) if active_values else 0.0


def _material_weighted_average(
    value_df1: float,
    value_df2: float,
    target_rows_df1: int,
    total_rows_df1: int,
    target_rows_df2: int,
    total_rows_df2: int,
) -> float:
    weights = [
        _material_side_weight(target_rows_df1, total_rows_df1),
        _material_side_weight(target_rows_df2, total_rows_df2),
    ]
    weighted_values = [
        value_df1 * weights[0],
        value_df2 * weights[1],
    ]
    denom = weights[0] + weights[1]
    if denom <= 0.0:
        return 0.0
    return sum(weighted_values) / denom


def _average_null_fraction(evaluation: _TierEvaluation) -> float:
    fractions = []
    if evaluation.target_rows_df1 > 0:
        fractions.append(float(evaluation.null_mask_df1.sum()) / evaluation.target_rows_df1)
    if evaluation.target_rows_df2 > 0:
        fractions.append(float(evaluation.null_mask_df2.sum()) / evaluation.target_rows_df2)
    if not fractions:
        return 0.0
    return sum(fractions) / len(fractions)
