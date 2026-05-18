"""Main orchestrator for join key scoring.

Runs all phases and produces a JoinKeyScoringResult.
"""

from __future__ import annotations

import re
import time
from typing import Dict, List, Tuple

import pandas as pd

from .models import (
    ColumnProfile,
    JoinKeyScoringResult,
    ScoredJoinKeyCandidate,
    SignalBreakdown,
)
from .profiler import profile_dataframe
from .signals import (
    SubstringArtifactsCache,
    compute_distribution_signal,
    is_temporal_like_profile,
    score_pair,
    score_pair_profile_only,
)
from .prefilter import generate_candidate_pairs, PREFILTER_MIN_PAIRS
from .composite import discover_composites
from .trial_join import CanonicalKeyCache, trial_join, classify_relationship
from .transforms import detect_transforms_needed
from .cascade import build_cascade_strategy

import logging

logger = logging.getLogger(__name__)

LARGE_DATASET_COMPOSITE_ROWS = 100_000
LARGE_DATASET_COMPOSITE_MIN_CONFIDENCE = 0.55
# Single-column date↔date joins are usually spurious as reconciliation keys; composites exempt.
TEMPORAL_ONLY_SINGLE_PAIR_DAMP = 0.20
_NAME_TOKEN_SPLIT = re.compile(r"[_\-\s.]+")
_GENERIC_IDENTIFIER_TOKENS = {"id", "user", "event", "record", "entity", "item", "row"}


def _signal_raw(candidate: ScoredJoinKeyCandidate, signal_name: str) -> float:
    """Get raw signal value from candidate breakdowns."""
    for sig in candidate.signals:
        if sig.signal_name == signal_name:
            return sig.raw_score
    return 0.0


def is_temporal_only_single_column_candidate(
    candidate: ScoredJoinKeyCandidate,
    column_profiles: Dict[str, ColumnProfile],
) -> bool:
    """True if candidate is a non-composite single-column pair with both sides temporal-like."""
    if candidate.is_composite:
        return False
    if len(candidate.df1_columns) != 1 or len(candidate.df2_columns) != 1:
        return False
    p1 = column_profiles.get(f"df1.{candidate.df1_columns[0]}")
    p2 = column_profiles.get(f"df2.{candidate.df2_columns[0]}")
    if not p1 or not p2:
        return False
    return is_temporal_like_profile(p1) and is_temporal_like_profile(p2)


def _name_tokens(name: str) -> set[str]:
    normalized = re.sub(r"([a-z])([A-Z])", r"\1_\2", name or "")
    return {token.lower() for token in _NAME_TOKEN_SPLIT.split(normalized) if token}


def _is_generic_identifier_name(name: str) -> bool:
    tokens = _name_tokens(name)
    if not tokens:
        return False
    if tokens == {"id"}:
        return True
    return "id" in tokens and len(tokens) <= 2 and tokens.issubset(_GENERIC_IDENTIFIER_TOKENS)


def _empirical_support(candidate: ScoredJoinKeyCandidate) -> float:
    support = max(
        _signal_raw(candidate, "value_overlap_jaccard"),
        _signal_raw(candidate, "directional_containment"),
        _signal_raw(candidate, "transform_aware_match"),
        _signal_raw(candidate, "substring_containment"),
    )
    if candidate.trial_join_metrics is not None:
        support = max(support, candidate.trial_join_metrics.match_rate)
    return support


def _is_measure_like(profile: ColumnProfile | None) -> bool:
    return bool(
        profile
        and (
            profile.semantic_type == "measure"
            or (
                profile.numeric_parse_rate > 0.95
                and profile.semantic_type not in {"identifier", "temporal", "dimension"}
            )
        )
    )


def _match_mode_from_candidate(candidate: ScoredJoinKeyCandidate) -> str:
    if _signal_raw(candidate, "substring_containment") > 0.50:
        return "substring"
    return "exact"


def _candidate_is_plausible_primary_identifier(
    candidate: ScoredJoinKeyCandidate,
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
) -> bool:
    if len(candidate.df1_columns) != 1 or len(candidate.df2_columns) != 1:
        return False
    p1 = profiles_1.get(candidate.df1_columns[0])
    p2 = profiles_2.get(candidate.df2_columns[0])
    if not p1 or not p2:
        return False
    if _signal_raw(candidate, "substring_containment") > 0.50:
        return True
    return (
        p1.semantic_type == "identifier"
        and p2.semantic_type == "identifier"
        and candidate.confidence >= 0.45
    )


def _has_two_strong_non_overlapping_singles(
    singles: List[ScoredJoinKeyCandidate],
) -> bool:
    strong = [
        candidate
        for candidate in singles[:10]
        if (
            not candidate.is_composite
            and len(candidate.df1_columns) == 1
            and len(candidate.df2_columns) == 1
            and candidate.confidence >= LARGE_DATASET_COMPOSITE_MIN_CONFIDENCE
        )
    ]
    for idx, first in enumerate(strong):
        for second in strong[idx + 1:]:
            if set(first.df1_columns) & set(second.df1_columns):
                continue
            if set(first.df2_columns) & set(second.df2_columns):
                continue
            return True
    return False


def score_join_keys(
    df1: pd.DataFrame,
    df2: pd.DataFrame,
) -> JoinKeyScoringResult:
    """Score all possible join key candidates between two DataFrames.

    Phases:
        1. Profile columns
        2. Score all N*M column pairs
        3. Discover composite keys (if needed)
        4. Trial join top candidates
        5. Rank and classify

    Args:
        df1: First DataFrame.
        df2: Second DataFrame.

    Returns:
        JoinKeyScoringResult with ranked candidates.
    """
    start = time.perf_counter()

    result = JoinKeyScoringResult()
    canonical_key_cache: CanonicalKeyCache = {}
    substring_cache = SubstringArtifactsCache()

    if df1.empty or df2.empty:
        result.elapsed_seconds = time.perf_counter() - start
        return result

    # Phase 1: Profile columns
    profiles_1 = profile_dataframe(df1)
    profiles_2 = profile_dataframe(df2)

    result.df1_columns_analyzed = len(profiles_1)
    result.df2_columns_analyzed = len(profiles_2)
    result.column_profiles = {**{f"df1.{k}": v for k, v in profiles_1.items()},
                              **{f"df2.{k}": v for k, v in profiles_2.items()}}

    # Phase 2: Score column pairs
    all_candidates: List[Tuple[float, ScoredJoinKeyCandidate]] = []

    m, n = len(profiles_1), len(profiles_2)
    total_possible = m * n
    result.total_possible_pairs = total_possible

    if total_possible > PREFILTER_MIN_PAIRS:
        # Layer 1: Candidate pair generation (multi-strategy union)
        candidate_pairs = generate_candidate_pairs(
            profiles_1,
            profiles_2,
            substring_cache=substring_cache,
        )
        result.prefilter_candidate_pairs = len(candidate_pairs)

        # Layer 1 scoring: profile-only (all but distribution_similarity)
        for col1, col2 in candidate_pairs:
            try:
                prof1, prof2 = profiles_1[col1], profiles_2[col2]
                signal_score, breakdowns = score_pair_profile_only(
                    prof1,
                    prof2,
                    substring_cache=substring_cache,
                )
                candidate = ScoredJoinKeyCandidate(
                    df1_columns=[col1],
                    df2_columns=[col2],
                    confidence=signal_score,
                    signals=breakdowns,
                )
                candidate.match_mode = _match_mode_from_candidate(candidate)
                all_candidates.append((signal_score, candidate))
            except Exception as e:
                logger.debug(f"Failed scoring pair ({col1}, {col2}): {e}")

        # Layer 2: Deferred distribution_similarity for top-N only
        all_candidates.sort(key=lambda x: x[0], reverse=True)
        top_n_distrib = max(50, m + n)
        for i in range(min(top_n_distrib, len(all_candidates))):
            score, cand = all_candidates[i]
            col1, col2 = cand.df1_columns[0], cand.df2_columns[0]
            try:
                dist_signal = compute_distribution_signal(
                    profiles_1[col1], profiles_2[col2], df1[col1], df2[col2]
                )
                cand.signals.append(dist_signal)
                cand.confidence = score + dist_signal.weighted_score
                all_candidates[i] = (cand.confidence, cand)
            except Exception as e:
                logger.debug(f"Failed distribution signal ({col1}, {col2}): {e}")
    else:
        # Small dataset: score all pairs with the full weighted signal set.
        for col1, prof1 in profiles_1.items():
            for col2, prof2 in profiles_2.items():
                try:
                    signal_score, breakdowns = score_pair(
                        prof1,
                        prof2,
                        df1[col1],
                        df2[col2],
                        substring_cache=substring_cache,
                    )
                    candidate = ScoredJoinKeyCandidate(
                        df1_columns=[col1],
                        df2_columns=[col2],
                        confidence=signal_score,
                        signals=breakdowns,
                    )
                    candidate.match_mode = _match_mode_from_candidate(candidate)
                    all_candidates.append((signal_score, candidate))
                except Exception as e:
                    logger.debug(f"Failed scoring pair ({col1}, {col2}): {e}")

    result.pairs_evaluated = len(all_candidates)

    if not all_candidates:
        result.elapsed_seconds = time.perf_counter() - start
        return result

    # Sort by score descending
    all_candidates.sort(key=lambda x: x[0], reverse=True)

    # Phase 3: Composite key discovery
    # Trigger when:
    # 1) No strong single-column key signal, or
    # 2) Top single columns are both non-unique (common composite-key scenario).
    max_single_score = all_candidates[0][0]
    singles = [c for _, c in all_candidates]
    top_single = singles[0]

    should_search_composites = max_single_score < 0.75
    if not should_search_composites and len(top_single.df1_columns) == 1 and len(top_single.df2_columns) == 1:
        top_col_1 = top_single.df1_columns[0]
        top_col_2 = top_single.df2_columns[0]
        p1 = profiles_1.get(top_col_1)
        p2 = profiles_2.get(top_col_2)
        if p1 and p2 and p1.uniqueness_ratio < 0.9 and p2.uniqueness_ratio < 0.9:
            should_search_composites = True

    if should_search_composites and max(len(df1), len(df2)) >= LARGE_DATASET_COMPOSITE_ROWS:
        should_search_composites = (
            _has_two_strong_non_overlapping_singles(singles)
            and not _candidate_is_plausible_primary_identifier(
                top_single,
                profiles_1,
                profiles_2,
            )
        )

    if should_search_composites:
        try:
            composites = discover_composites(
                singles[:10],
                df1,
                df2,
                profiles_1,
                profiles_2,
                canonical_key_cache=canonical_key_cache,
            )
            for comp in composites:
                all_candidates.append((comp.confidence, comp))
            result.composite_keys_searched = True
        except Exception as e:
            logger.debug(f"Composite key discovery failed: {e}")

    # Re-sort after potential composite additions
    all_candidates.sort(key=lambda x: x[0], reverse=True)

    # Phase 4: Trial join validation on top ranked candidates.
    top_n = 10
    for i in range(min(top_n, len(all_candidates))):
        score, candidate = all_candidates[i]
        if candidate.is_composite and candidate.trial_join_metrics:
            # Composites already have trial join from discovery phase
            continue

        try:
            metrics = trial_join(
                df1,
                df2,
                candidate.df1_columns,
                candidate.df2_columns,
                profiles_1=profiles_1,
                profiles_2=profiles_2,
                canonical_key_cache=canonical_key_cache,
            )
            candidate.trial_join_metrics = metrics
            candidate.relationship_type = classify_relationship(metrics)
            substring = _signal_raw(candidate, "substring_containment")

            # Strong embedded-key matches should not be penalized by an exact
            # equality trial join, which does not reflect substring-backed joins.
            if substring > 0.50 and metrics.match_rate == 0.0:
                candidate.confidence = score
            else:
                # Final confidence: 85% signal + 15% trial
                candidate.confidence = 0.85 * score + 0.15 * metrics.trial_score
            # Additional dampening for severe many-to-many joins.
            # This reduces false positives on low-cardinality columns that can
            # score well on overlap but create join explosion.
            if metrics.explosion_ratio > 2.0 and metrics.one_to_one_ratio < 0.2:
                damp = max(0.5, 1.0 - 0.1 * (metrics.explosion_ratio - 2.0))
                candidate.confidence *= damp
            all_candidates[i] = (candidate.confidence, candidate)
        except Exception:
            # Trial join failed: use signal score directly
            candidate.confidence = score
            all_candidates[i] = (candidate.confidence, candidate)

    # Phase 4.1: Option A — demote exact candidates with zero match_rate
    # below the best trial-validated exact candidate with match_rate>0.
    #
    # Rationale: if we have empirical evidence that one candidate matches keys
    # and another does not (under exact equality), the non-matching candidate
    # should not outrank the matching one purely on profile signals.
    #
    # Safety: substring/embedded-ID candidates can have match_rate==0 under
    # equality joins; those are handled by the substring escape hatch above
    # and typically have match_mode="substring".
    best_nonzero_match_conf: float | None = None
    for _, cand in all_candidates[:top_n]:
        tm = cand.trial_join_metrics
        if tm is None:
            continue
        if cand.match_mode != "exact":
            continue
        if tm.match_rate > 0.0:
            if best_nonzero_match_conf is None or cand.confidence > best_nonzero_match_conf:
                best_nonzero_match_conf = float(cand.confidence)

    if best_nonzero_match_conf is not None:
        cap = best_nonzero_match_conf - 1e-6
        for i, (_, cand) in enumerate(all_candidates[:top_n]):
            tm = cand.trial_join_metrics
            if tm is None:
                continue
            if cand.match_mode != "exact":
                continue
            if tm.match_rate == 0.0 and cand.confidence > cap:
                cand.confidence = cap
                all_candidates[i] = (cand.confidence, cand)

        all_candidates.sort(key=lambda x: x[0], reverse=True)

    # Additional safety dampening for measure-like candidates that validate as
    # broad N:M or high-unmatched joins. Keep them available, but lower their
    # chance of becoming the primary strategy.
    for i, (_, cand) in enumerate(all_candidates):
        if cand.is_composite or len(cand.df1_columns) != 1 or len(cand.df2_columns) != 1:
            continue
        if cand.trial_join_metrics is None:
            continue

        col1 = cand.df1_columns[0]
        col2 = cand.df2_columns[0]
        p1 = profiles_1.get(col1)
        p2 = profiles_2.get(col2)
        if not (_is_measure_like(p1) and _is_measure_like(p2)):
            continue

        metrics = cand.trial_join_metrics
        damp = 1.0
        if cand.relationship_type == "N:M" and metrics.explosion_ratio > 2.0:
            damp *= 0.70
        if metrics.unmatched_pct > 0.35:
            damp *= 0.75
        if damp < 1.0:
            cand.confidence *= damp
            all_candidates[i] = (cand.confidence, cand)

    # Phase 4.4: Boost high-quality identifier-to-identifier single keys.
    # This is data-driven (semantic + statistics) and keeps lexical cues
    # as a tie-breaker, not the primary driver.
    #
    # Confidence can still reach 1.0 when: (1) min_side_coverage is high (~0.93+), so
    # max_allowed=min(1,coverage+0.2) is 1.0; (2) Phase-4 pre-boost (0.85*signal+0.15*trial)
    # is strong; (3) boost stacks (overlap, substring x1.2, etc.) so pre*boost >= 1.0.
    # That differs from legacy-only tables that assumed lower pre-boost (e.g. ~0.907 cap).
    for i, (score, cand) in enumerate(all_candidates):
        if cand.is_composite or len(cand.df1_columns) != 1 or len(cand.df2_columns) != 1:
            continue

        col1 = cand.df1_columns[0]
        col2 = cand.df2_columns[0]
        p1 = profiles_1.get(col1)
        p2 = profiles_2.get(col2)
        if not p1 or not p2:
            continue
        if p1.semantic_type != "identifier" or p2.semantic_type != "identifier":
            continue

        name_sim = _signal_raw(cand, "name_similarity")
        containment = _signal_raw(cand, "directional_containment")
        overlap = _signal_raw(cand, "value_overlap_jaccard")
        substring = _signal_raw(cand, "substring_containment")

        boost = 1.0

        # Data-driven boost (primary): value overlap/containment
        overlap_max = max(containment, overlap)
        if overlap_max > 0.5:
            boost += 0.15
        elif overlap_max > 0.2:
            boost += 0.10
        elif overlap_max > 0.05:
            boost += 0.05

        # Semantic confidence boost
        avg_sem_conf = (p1.semantic_confidence + p2.semantic_confidence) / 2
        if avg_sem_conf > 0.80:
            boost += 0.08
        elif avg_sem_conf > 0.65:
            boost += 0.05

        # Name similarity as tie-breaker only (reduced role)
        if name_sim >= 0.8:
            boost += 0.05
        elif name_sim >= 0.6:
            boost += 0.03

        if substring > 0.75:
            boost *= 1.20
        elif substring > 0.50:
            boost *= 1.12
        elif substring > 0.25:
            boost *= 1.06

        tm = cand.trial_join_metrics
        if tm is None:
            coverage = 1.0
        elif tm.match_rate == 0.0:
            # Equality trial join missed substring/embedded keys; min_side_coverage is not meaningful.
            coverage = 1.0
        else:
            coverage = tm.min_side_coverage

        max_allowed = min(1.0, coverage + 0.20)
        pre_phase44 = cand.confidence
        boosted = pre_phase44 * boost
        capped_boost = min(max_allowed, boosted)
        # Phase 4.4 is intended to boost high-quality identifier pairs; it should
        # not reduce confidence compared to the pre-Phase-4.4 value.
        post_phase44 = max(pre_phase44, capped_boost)
        cand.confidence = post_phase44
        all_candidates[i] = (cand.confidence, cand)

    # Phase 4.5: Context-aware measure dampening
    # If any high-ranked candidate is an identifier-identifier pair with decent
    # confidence, suppress measure-only candidates. This prevents financial
    # columns from ranking above proper identifiers while preserving test6
    # (where no identifier pair exists).
    top_window = [c for _, c in all_candidates[:50]]
    has_strong_identifier = False
    for cand in top_window:
        if len(cand.df1_columns) == 1 and len(cand.df2_columns) == 1:
            col1 = cand.df1_columns[0]
            col2 = cand.df2_columns[0]
            p1 = profiles_1.get(col1)
            p2 = profiles_2.get(col2)
            if (p1 and p2
                    and p1.semantic_type == "identifier"
                    and p2.semantic_type == "identifier"
                    and cand.confidence > 0.45):
                overlap = _signal_raw(cand, "value_overlap_jaccard")
                containment = _signal_raw(cand, "directional_containment")
                substring = _signal_raw(cand, "substring_containment")
                name_sim = _signal_raw(cand, "name_similarity")
                if (
                        max(overlap, containment) > 0.15
                        or substring > 0.50
                        or name_sim > 0.55
                ):
                    has_strong_identifier = True
                    break

    if has_strong_identifier:
        for i, (score, cand) in enumerate(all_candidates):
            if len(cand.df1_columns) == 1 and len(cand.df2_columns) == 1:
                col1 = cand.df1_columns[0]
                col2 = cand.df2_columns[0]
                p1 = profiles_1.get(col1)
                p2 = profiles_2.get(col2)
                if (p1 and p2
                        and _is_measure_like(p1)
                        and _is_measure_like(p2)):
                    # Keep measure-measure candidates available, but strongly
                    # de-prioritize them when a credible identifier pair exists.
                    damp = 0.25
                    if col1.strip().lower() == col2.strip().lower():
                        damp = 0.15
                    cand.confidence *= damp
                    all_candidates[i] = (cand.confidence, cand)

    # Phase 4.6: Demote exact candidates with no empirical join evidence.
    # These pairs may look attractive lexically/structurally (id/event_id),
    # but they should not outrank business references or become authoritative
    # plans when overlap, containment, and trial validation are all zero.
    for i, (score, cand) in enumerate(all_candidates):
        if cand.is_composite or len(cand.df1_columns) != 1 or len(cand.df2_columns) != 1:
            continue
        if cand.match_mode != "exact":
            continue
        if _empirical_support(cand) > 0.0:
            continue

        col1 = cand.df1_columns[0]
        col2 = cand.df2_columns[0]
        p1 = profiles_1.get(col1)
        p2 = profiles_2.get(col2)

        capped = min(cand.confidence, 0.45)
        if (
            p1 and p2
            and p1.semantic_type == "identifier"
            and p2.semantic_type == "identifier"
        ):
            generic_sides = int(_is_generic_identifier_name(col1)) + int(_is_generic_identifier_name(col2))
            if generic_sides == 2:
                capped *= 0.65
            elif generic_sides == 1:
                capped *= 0.85

        cand.confidence = capped
        all_candidates[i] = (cand.confidence, cand)

    # Re-sort after dampening
    all_candidates.sort(key=lambda x: x[0], reverse=True)

    # Phase 4.7: Demote temporal-only single-column pairs (e.g. date ↔ order_date).
    # Composite keys (date + id on both sides) are not penalized.
    for i, (score, cand) in enumerate(all_candidates):
        if cand.is_composite or len(cand.df1_columns) != 1 or len(cand.df2_columns) != 1:
            continue
        p1 = profiles_1.get(cand.df1_columns[0])
        p2 = profiles_2.get(cand.df2_columns[0])
        if not p1 or not p2:
            continue
        if is_temporal_like_profile(p1) and is_temporal_like_profile(p2):
            cand.confidence *= TEMPORAL_ONLY_SINGLE_PAIR_DAMP
            all_candidates[i] = (cand.confidence, cand)

    all_candidates.sort(key=lambda x: x[0], reverse=True)

    # Phase 5: Ranking + classification
    # Final sort
    final_candidates = [c for _, c in all_candidates]
    final_candidates.sort(key=lambda c: c.confidence, reverse=True)

    # Compute confidence margins and assign recommendations
    for i, candidate in enumerate(final_candidates):
        if i == 0 and len(final_candidates) > 1:
            candidate.confidence_margin = candidate.confidence - final_candidates[1].confidence
        elif i > 0:
            candidate.confidence_margin = final_candidates[i - 1].confidence - candidate.confidence
        else:
            candidate.confidence_margin = candidate.confidence

        # Recommendation labels
        if candidate.confidence > 0.75:
            candidate.recommendation = "strong"
        elif candidate.confidence > 0.50:
            candidate.recommendation = "moderate"
        elif candidate.confidence > 0.30:
            candidate.recommendation = "weak"
        else:
            candidate.recommendation = "weak"

        # Override to ambiguous if margin is too small for top candidates
        if i < 2 and candidate.confidence_margin < 0.10 and candidate.confidence > 0.30:
            candidate.recommendation = "ambiguous"

        # Detect transforms needed
        if not candidate.is_composite and len(candidate.df1_columns) == 1:
            col1 = candidate.df1_columns[0]
            col2 = candidate.df2_columns[0]
            if col1 in profiles_1 and col2 in profiles_2:
                candidate.transforms_needed = detect_transforms_needed(
                    profiles_1[col1].raw_unique_values,
                    profiles_2[col2].raw_unique_values,
                    profiles_1[col1].canonical_values,
                    profiles_2[col2].canonical_values,
                )

    result.candidates = final_candidates
    try:
        result.cascade_strategy = build_cascade_strategy(
            df1,
            df2,
            final_candidates,
            profiles_1=profiles_1,
            profiles_2=profiles_2,
            canonical_key_cache=canonical_key_cache,
            substring_cache=substring_cache,
        )
    except Exception as e:
        logger.warning(f"Cascade strategy assembly failed (non-critical): {e}")
    result.elapsed_seconds = time.perf_counter() - start

    return result
