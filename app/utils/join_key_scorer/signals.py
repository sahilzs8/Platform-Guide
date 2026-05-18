"""Phase 2: Pairwise scoring signals for join key identification.

11 weighted signals plus one auxiliary substring-evidence breakdown.
Weighted signals sum to 1.0; the substring breakdown is weightless and
used by later ranking heuristics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import difflib
import re
from typing import Iterable, List, Tuple

import numpy as np
import pandas as pd

from .models import ColumnProfile, SignalBreakdown

# Signal weights (normalized to sum to 1.0)
SIGNAL_WEIGHTS = {
    "name_similarity": 0.07,
    "value_overlap_jaccard": 0.14,
    "directional_containment": 0.13,
    "pattern_match": 0.10,
    "cardinality_compatibility": 0.08,
    "entropy_penalty": 0.09,
    "type_compatibility": 0.07,
    "distribution_similarity": 0.07,
    "null_profile_compatibility": 0.06,
    "transform_aware_match": 0.07,
    "semantic_role_penalty": 0.12,
}

_TOKEN_SPLIT = re.compile(r"[_\-\s.]+")
_PURE_NUMERIC = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_MIN_SUBSTRING_LEN = 4
_INDEX_LIKE_TOKENS = {"#", "idx", "index", "row", "rownum", "serial", "serialno", "sno", "srno"}
_SUBSTRING_EXCLUDED_PATTERNS = {"email", "phone", "iso_date", "us_date"}


@dataclass
class _SubstringProfileArtifacts:
    values: tuple[str, ...]
    avg_len: float
    ngram_index: dict[str, set[str]] | None = None


@dataclass
class SubstringArtifactsCache:
    profile_artifacts: dict[int, _SubstringProfileArtifacts] = field(default_factory=dict)
    pair_matches: dict[
        tuple[int, int],
        tuple[set[str], set[str], tuple[str, ...], tuple[str, ...]],
    ] = field(default_factory=dict)


def _tokenize(name: str) -> List[str]:
    """Split column name into lowercase tokens."""
    # Also split on camelCase boundaries
    s = re.sub(r"([a-z])([A-Z])", r"\1_\2", name)
    return [t.lower() for t in _TOKEN_SPLIT.split(s) if t]


def name_similarity(col_a: str, col_b: str) -> float:
    """Signal 1: Lightweight lexical similarity (non-dominant signal).

    This intentionally avoids domain keyword dictionaries and keeps
    lexical influence smaller than value/statistics-based signals.
    """
    a_lower = col_a.lower()
    b_lower = col_b.lower()

    # Exact match (case-insensitive)
    if a_lower == b_lower:
        return 1.0

    tokens_a = set(_tokenize(col_a))
    tokens_b = set(_tokenize(col_b))

    token_jaccard = 0.0
    token_containment = 0.0
    if tokens_a and tokens_b:
        token_jaccard = len(tokens_a & tokens_b) / len(tokens_a | tokens_b)
        token_containment = len(tokens_a & tokens_b) / min(len(tokens_a), len(tokens_b))

    seq_ratio = difflib.SequenceMatcher(None, a_lower, b_lower).ratio()

    # Blend raw string and token overlap; containment helps alias-like names.
    return max(seq_ratio, 0.7 * token_jaccard + 0.3 * token_containment)


def value_overlap_jaccard(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Signal 2: Jaccard overlap on canonical values."""
    a = profile_a.canonical_values
    b = profile_b.canonical_values

    if not a or not b:
        return 0.0

    intersection = len(a & b)
    union = len(a | b)

    if union == 0:
        return 0.0
    base = intersection / union
    return base * _uniqueness_reliability(profile_a, profile_b)


def directional_containment(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Signal 3: Directional containment for PK/FK subset relationships."""
    a = profile_a.canonical_values
    b = profile_b.canonical_values

    if not a or not b:
        return 0.0

    intersection = len(a & b)
    min_size = min(len(a), len(b))

    if min_size == 0:
        return 0.0
    base = intersection / min_size
    return base * _uniqueness_reliability(profile_a, profile_b)


def substring_containment(
    profile_a: ColumnProfile,
    profile_b: ColumnProfile,
    *,
    cache: SubstringArtifactsCache | None = None,
) -> float:
    """Auxiliary signal for embedded identifier relationships.

    Scores how many shorter unique values are found as substrings inside the
    longer side after canonicalization. Numeric-only values and values shorter
    than four characters are ignored to avoid amount/date noise.
    """
    matched_a, matched_b, filtered_a, filtered_b = substring_match_profiles(
        profile_a,
        profile_b,
        cache=cache,
    )
    if not filtered_a or not filtered_b:
        return 0.0

    avg_len_a = sum(len(v) for v in filtered_a) / len(filtered_a)
    avg_len_b = sum(len(v) for v in filtered_b) / len(filtered_b)
    short_coverage = 0.0
    if avg_len_a <= avg_len_b:
        short_coverage = len(matched_a) / len(filtered_a)
    else:
        short_coverage = len(matched_b) / len(filtered_b)

    long_coverage = 0.0
    if (
        profile_a.semantic_type == "identifier"
        and profile_b.semantic_type == "identifier"
        and filtered_a
        and filtered_b
    ):
        if avg_len_a <= avg_len_b:
            long_coverage = len(matched_b) / len(filtered_b)
        else:
            long_coverage = len(matched_a) / len(filtered_a)

    return max(short_coverage, long_coverage)


def substring_match_profiles(
    profile_a: ColumnProfile,
    profile_b: ColumnProfile,
    *,
    cache: SubstringArtifactsCache | None = None,
) -> tuple[set[str], set[str], tuple[str, ...], tuple[str, ...]]:
    """Return matched substring values using cached per-profile artifacts."""
    if not _should_attempt_substring_pair(profile_a, profile_b, cache=cache):
        return set(), set(), tuple(), tuple()

    cache_key = None
    if cache is not None:
        cache_key = (id(profile_a), id(profile_b))
        cached = cache.pair_matches.get(cache_key)
        if cached is not None:
            return cached

    artifacts_a = _substring_profile_artifacts(profile_a, cache)
    artifacts_b = _substring_profile_artifacts(profile_b, cache)
    filtered_a = artifacts_a.values
    filtered_b = artifacts_b.values
    if not filtered_a or not filtered_b:
        result = (set(), set(), filtered_a, filtered_b)
        if cache is not None and cache_key is not None:
            cache.pair_matches[cache_key] = result
        return result

    if artifacts_a.avg_len <= artifacts_b.avg_len:
        short_profile, short_artifacts = profile_a, artifacts_a
        long_profile, long_artifacts = profile_b, artifacts_b
    else:
        short_profile, short_artifacts = profile_b, artifacts_b
        long_profile, long_artifacts = profile_a, artifacts_a

    gram_index = long_artifacts.ngram_index
    if gram_index is None:
        gram_index = _build_ngram_index(list(long_artifacts.values))
        if cache is not None:
            cache.profile_artifacts[id(long_profile)].ngram_index = gram_index
    if not gram_index:
        result = (set(), set(), filtered_a, filtered_b)
        if cache is not None and cache_key is not None:
            cache.pair_matches[cache_key] = result
        return result

    matched_short: set[str] = set()
    matched_long: set[str] = set()
    for short_val in short_artifacts.values:
        matched_candidates = _matching_long_candidates(short_val, gram_index)
        if not matched_candidates:
            continue
        matched_short.add(short_val)
        matched_long.update(matched_candidates)

    if short_profile is profile_a:
        result = (matched_short, matched_long, filtered_a, filtered_b)
    else:
        result = (matched_long, matched_short, filtered_a, filtered_b)

    if cache is not None and cache_key is not None:
        cache.pair_matches[cache_key] = result
        reverse_key = (cache_key[1], cache_key[0])
        cache.pair_matches[reverse_key] = (result[1], result[0], filtered_b, filtered_a)
    return result


def substring_match_value_sets(
    values_a: Iterable[str],
    values_b: Iterable[str],
) -> tuple[set[str], set[str], set[str], set[str]]:
    """Return matched canonical values for both sides under substring logic.

    The shorter-value side is treated as the identifier candidate embedded in
    the longer-value side. Returned sets are expressed in the original side
    orientation regardless of which side is shorter.
    """
    filtered_a = set(_prepare_substring_values(values_a))
    filtered_b = set(_prepare_substring_values(values_b))
    if not filtered_a or not filtered_b:
        return set(), set(), filtered_a, filtered_b

    short_vals, long_vals = _short_long_values(list(filtered_a), list(filtered_b))
    if not short_vals or not long_vals:
        return set(), set(), filtered_a, filtered_b

    gram_index = _build_ngram_index(long_vals)
    if not gram_index:
        return set(), set(), filtered_a, filtered_b

    matched_short: set[str] = set()
    matched_long: set[str] = set()
    for short_val in short_vals:
        matched_candidates = _matching_long_candidates(short_val, gram_index)
        if not matched_candidates:
            continue
        matched_short.add(short_val)
        matched_long.update(matched_candidates)

    if set(short_vals) == filtered_a:
        return matched_short, matched_long, filtered_a, filtered_b
    return matched_long, matched_short, filtered_a, filtered_b


def pattern_match(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Signal 4: Shared structural pattern compatibility."""
    pat_a = profile_a.detected_pattern
    pat_b = profile_b.detected_pattern

    # No pattern on either side -> neutral
    if pat_a is None and pat_b is None:
        return 0.5

    # Different patterns
    if pat_a != pat_b:
        return 0.0

    # Same pattern - score based on match rates
    avg_rate = (profile_a.pattern_match_rate + profile_b.pattern_match_rate) / 2
    if avg_rate > 0.5:
        return 1.0
    elif avg_rate > 0.2:
        return 0.6
    return 0.3


def cardinality_compatibility(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Signal 5: Uniqueness ratio compatibility."""
    ratio_diff = 1.0 - abs(profile_a.uniqueness_ratio - profile_b.uniqueness_ratio)
    pk_bonus = 0.1 if max(profile_a.uniqueness_ratio, profile_b.uniqueness_ratio) > 0.9 else 0.0
    return min(ratio_diff + pk_bonus, 1.0)


def entropy_penalty(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Signal 6: Entropy-based low-cardinality penalty."""
    ent_a = profile_a.entropy
    ent_b = profile_b.entropy

    if ent_a < 0.3 and ent_b < 0.3:
        return 0.1  # Strong penalty
    if ent_a < 0.5 or ent_b < 0.5:
        return 0.5  # Mild penalty
    return 1.0


def type_compatibility(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Signal 7: Logical type compatibility."""
    t_a = profile_a.dtype_category
    t_b = profile_b.dtype_category

    if t_a == t_b:
        return 1.0

    pair = frozenset({t_a, t_b})

    if pair == frozenset({"numeric", "numeric"}):
        return 1.0
    if pair == frozenset({"string", "numeric"}):
        return 0.6
    if pair == frozenset({"string", "datetime"}):
        return 0.5

    # int <-> float both map to "numeric" in our profiler, but handle edge cases
    return 0.0


def distribution_similarity(
    profile_a: ColumnProfile, profile_b: ColumnProfile,
    series_a: pd.Series, series_b: pd.Series
) -> float:
    """Signal 8: Distribution similarity between two columns."""
    t_a = profile_a.dtype_category
    t_b = profile_b.dtype_category

    try:
        if t_a == "numeric" and t_b == "numeric":
            base = _numeric_distribution_similarity(series_a, series_b)
        elif t_a == "string" and t_b == "string":
            base = _string_distribution_similarity(series_a, series_b)
        elif t_a == "datetime" and t_b == "datetime":
            base = _datetime_distribution_similarity(series_a, series_b)
        else:
            return 0.0
        return base * _uniqueness_reliability(profile_a, profile_b)
    except Exception:
        pass
    return 0.0


def _uniqueness_reliability(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Reliability factor for overlap-like signals based on uniqueness.

    Low-cardinality columns can have inflated overlap/containment even when
    they are poor join keys. This factor reduces their influence.
    """
    # Backward-compatibility for synthetic test profiles where uniqueness
    # stats are not populated.
    if (
        profile_a.total_count == 0
        and profile_b.total_count == 0
        and profile_a.unique_count == 0
        and profile_b.unique_count == 0
    ):
        return 1.0

    max_uniqueness = max(profile_a.uniqueness_ratio, profile_b.uniqueness_ratio)

    if max_uniqueness < 0.02:
        return 0.05
    if max_uniqueness < 0.05:
        return 0.15
    if max_uniqueness < 0.10:
        return 0.35
    if max_uniqueness < 0.20:
        return 0.60
    return 1.0


def _numeric_distribution_similarity(series_a: pd.Series, series_b: pd.Series) -> float:
    """Histogram intersection for numeric columns."""
    a = pd.to_numeric(series_a, errors="coerce").dropna()
    b = pd.to_numeric(series_b, errors="coerce").dropna()

    if len(a) == 0 or len(b) == 0:
        return 0.0

    all_vals = np.concatenate([a.values, b.values])
    lo, hi = np.min(all_vals), np.max(all_vals)
    if lo == hi:
        return 1.0

    bins = np.linspace(lo, hi, 11)
    hist_a, _ = np.histogram(a, bins=bins, density=True)
    hist_b, _ = np.histogram(b, bins=bins, density=True)

    # Normalize to sum to 1
    sum_a = hist_a.sum()
    sum_b = hist_b.sum()
    if sum_a > 0:
        hist_a = hist_a / sum_a
    if sum_b > 0:
        hist_b = hist_b / sum_b

    return float(np.minimum(hist_a, hist_b).sum())


def _string_distribution_similarity(series_a: pd.Series, series_b: pd.Series) -> float:
    """Top-20 frequency overlap for string columns."""
    top_a = set(series_a.dropna().value_counts().head(20).index)
    top_b = set(series_b.dropna().value_counts().head(20).index)

    if not top_a or not top_b:
        return 0.0

    overlap = len(top_a & top_b)
    return overlap / max(len(top_a), len(top_b))


def _datetime_distribution_similarity(series_a: pd.Series, series_b: pd.Series) -> float:
    """Range overlap fraction for datetime columns."""
    a = pd.to_datetime(series_a, errors="coerce").dropna()
    b = pd.to_datetime(series_b, errors="coerce").dropna()

    if len(a) == 0 or len(b) == 0:
        return 0.0

    min_a, max_a = a.min(), a.max()
    min_b, max_b = b.min(), b.max()

    overlap_start = max(min_a, min_b)
    overlap_end = min(max_a, max_b)

    if overlap_start > overlap_end:
        return 0.0

    total_start = min(min_a, min_b)
    total_end = max(max_a, max_b)
    total_range = (total_end - total_start).total_seconds()

    if total_range == 0:
        return 1.0

    overlap_range = (overlap_end - overlap_start).total_seconds()
    return overlap_range / total_range


def null_profile_compatibility(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Signal 9: Null rate similarity."""
    null_rate_diff = abs(profile_a.null_rate - profile_b.null_rate)

    if null_rate_diff < 0.05:
        return 1.0
    elif null_rate_diff < 0.15:
        return 0.7
    elif null_rate_diff < 0.30:
        return 0.4
    return 0.1


def transform_aware_match(
    profile_a: ColumnProfile, profile_b: ColumnProfile, raw_jaccard: float
) -> float:
    """Signal 10: Measures overlap gain from canonical transforms."""
    canonical_a = profile_a.canonical_values
    canonical_b = profile_b.canonical_values

    if not canonical_a or not canonical_b:
        return 0.0

    canonical_intersection = len(canonical_a & canonical_b)
    canonical_union = len(canonical_a | canonical_b)

    if canonical_union == 0:
        return 0.0

    canonical_jaccard = canonical_intersection / canonical_union
    return max(0.0, canonical_jaccard - raw_jaccard)


def substring_signal(
    profile_a: ColumnProfile,
    profile_b: ColumnProfile,
    *,
    cache: SubstringArtifactsCache | None = None,
) -> SignalBreakdown:
    """Compute the auxiliary substring signal as an inspectable breakdown."""
    raw_score = substring_containment(profile_a, profile_b, cache=cache)
    return SignalBreakdown(
        signal_name="substring_containment",
        raw_score=max(0.0, min(1.0, raw_score)),
        weight=0.0,
        weighted_score=0.0,
    )


def semantic_role_penalty(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Signal 11: Penalty based on semantic type pairing.

    Suppresses measure-measure and identifier-measure pairs while
    boosting identifier-identifier pairs.
    """
    type_a = profile_a.semantic_type
    type_b = profile_b.semantic_type
    pair = frozenset({type_a, type_b})

    # Blend with neutral when semantic inference is uncertain.
    confidence = min(profile_a.semantic_confidence, profile_b.semantic_confidence)
    neutral = 0.60

    # identifier ↔ identifier: boost
    if type_a == "identifier" and type_b == "identifier":
        base = 1.0
    # measure ↔ measure: moderate penalty
    elif type_a == "measure" and type_b == "measure":
        base = 0.20
    # identifier ↔ measure: strong penalty
    elif pair == frozenset({"identifier", "measure"}):
        base = 0.08
    # temporal ↔ anything
    elif "temporal" in pair:
        base = 0.45
    # dimension ↔ dimension
    elif type_a == "dimension" and type_b == "dimension":
        base = 0.25
    # unknown ↔ unknown: neutral
    elif type_a == "unknown" and type_b == "unknown":
        base = neutral
    # Mixed pairs (dimension ↔ identifier, etc.): mild neutral
    else:
        base = 0.55

    # If semantic confidence is low, avoid over-penalizing.
    confidence = max(0.0, min(1.0, confidence))
    return confidence * base + (1.0 - confidence) * neutral


def _raw_value_overlap_jaccard(profile_a: ColumnProfile, profile_b: ColumnProfile) -> float:
    """Jaccard overlap on raw (untransformed) unique values."""
    a = profile_a.raw_unique_values
    b = profile_b.raw_unique_values

    if not a or not b:
        return 0.0

    intersection = len(a & b)
    union = len(a | b)
    if union == 0:
        return 0.0
    return intersection / union


def score_pair(
    profile_a: ColumnProfile,
    profile_b: ColumnProfile,
    series_a: pd.Series,
    series_b: pd.Series,
    *,
    substring_cache: SubstringArtifactsCache | None = None,
) -> Tuple[float, List[SignalBreakdown]]:
    """Score a pair of columns using all 10 signals.

    Returns:
        Tuple of (composite_score, signal_breakdowns).
    """
    breakdowns: List[SignalBreakdown] = []
    total_score = 0.0

    signal_funcs = [
        ("name_similarity", lambda: name_similarity(profile_a.name, profile_b.name)),
        ("value_overlap_jaccard", lambda: value_overlap_jaccard(profile_a, profile_b)),
        ("directional_containment", lambda: directional_containment(profile_a, profile_b)),
        ("pattern_match", lambda: pattern_match(profile_a, profile_b)),
        ("cardinality_compatibility", lambda: cardinality_compatibility(profile_a, profile_b)),
        ("entropy_penalty", lambda: entropy_penalty(profile_a, profile_b)),
        ("type_compatibility", lambda: type_compatibility(profile_a, profile_b)),
        ("distribution_similarity", lambda: distribution_similarity(profile_a, profile_b, series_a, series_b)),
        ("null_profile_compatibility", lambda: null_profile_compatibility(profile_a, profile_b)),
        ("semantic_role_penalty", lambda: semantic_role_penalty(profile_a, profile_b)),
    ]

    # Compute raw jaccard (pre-transform) for transform_aware_match.
    raw_jaccard = _raw_value_overlap_jaccard(profile_a, profile_b)

    for signal_name, func in signal_funcs:
        weight = SIGNAL_WEIGHTS[signal_name]
        try:
            raw_score = func()
            raw_score = max(0.0, min(1.0, raw_score))
        except Exception:
            raw_score = 0.0

        weighted = raw_score * weight
        total_score += weighted
        breakdowns.append(SignalBreakdown(
            signal_name=signal_name,
            raw_score=raw_score,
            weight=weight,
            weighted_score=weighted,
        ))

    # Signal 10: transform_aware_match
    weight_10 = SIGNAL_WEIGHTS["transform_aware_match"]
    try:
        raw_10 = transform_aware_match(profile_a, profile_b, raw_jaccard)
        raw_10 = max(0.0, min(1.0, raw_10))
    except Exception:
        raw_10 = 0.0
    weighted_10 = raw_10 * weight_10
    total_score += weighted_10
    breakdowns.append(SignalBreakdown(
        signal_name="transform_aware_match",
        raw_score=raw_10,
        weight=weight_10,
        weighted_score=weighted_10,
    ))

    breakdowns.append(substring_signal(profile_a, profile_b, cache=substring_cache))

    return total_score, breakdowns


def score_pair_profile_only(
    profile_a: ColumnProfile,
    profile_b: ColumnProfile,
    *,
    substring_cache: SubstringArtifactsCache | None = None,
) -> Tuple[float, List[SignalBreakdown]]:
    """Score a pair using profile data only (10/11 signals, weight 0.93).

    Excludes distribution_similarity which requires raw Series.

    Returns:
        Tuple of (composite_score, signal_breakdowns).
    """
    breakdowns: List[SignalBreakdown] = []
    total_score = 0.0

    signal_funcs = [
        ("name_similarity", lambda: name_similarity(profile_a.name, profile_b.name)),
        ("value_overlap_jaccard", lambda: value_overlap_jaccard(profile_a, profile_b)),
        ("directional_containment", lambda: directional_containment(profile_a, profile_b)),
        ("pattern_match", lambda: pattern_match(profile_a, profile_b)),
        ("cardinality_compatibility", lambda: cardinality_compatibility(profile_a, profile_b)),
        ("entropy_penalty", lambda: entropy_penalty(profile_a, profile_b)),
        ("type_compatibility", lambda: type_compatibility(profile_a, profile_b)),
        ("null_profile_compatibility", lambda: null_profile_compatibility(profile_a, profile_b)),
        ("semantic_role_penalty", lambda: semantic_role_penalty(profile_a, profile_b)),
    ]

    raw_jaccard = _raw_value_overlap_jaccard(profile_a, profile_b)

    for signal_name, func in signal_funcs:
        weight = SIGNAL_WEIGHTS[signal_name]
        try:
            raw_score = func()
            raw_score = max(0.0, min(1.0, raw_score))
        except Exception:
            raw_score = 0.0

        weighted = raw_score * weight
        total_score += weighted
        breakdowns.append(SignalBreakdown(
            signal_name=signal_name,
            raw_score=raw_score,
            weight=weight,
            weighted_score=weighted,
        ))

    # transform_aware_match
    weight_10 = SIGNAL_WEIGHTS["transform_aware_match"]
    try:
        raw_10 = transform_aware_match(profile_a, profile_b, raw_jaccard)
        raw_10 = max(0.0, min(1.0, raw_10))
    except Exception:
        raw_10 = 0.0
    weighted_10 = raw_10 * weight_10
    total_score += weighted_10
    breakdowns.append(SignalBreakdown(
        signal_name="transform_aware_match",
        raw_score=raw_10,
        weight=weight_10,
        weighted_score=weighted_10,
    ))

    breakdowns.append(substring_signal(profile_a, profile_b, cache=substring_cache))

    return total_score, breakdowns


def compute_distribution_signal(
    profile_a: ColumnProfile,
    profile_b: ColumnProfile,
    series_a: pd.Series,
    series_b: pd.Series,
) -> SignalBreakdown:
    """Compute distribution_similarity signal only.

    Returns:
        SignalBreakdown for the distribution_similarity signal.
    """
    weight = SIGNAL_WEIGHTS["distribution_similarity"]
    try:
        raw_score = distribution_similarity(profile_a, profile_b, series_a, series_b)
        raw_score = max(0.0, min(1.0, raw_score))
    except Exception:
        raw_score = 0.0

    return SignalBreakdown(
        signal_name="distribution_similarity",
        raw_score=raw_score,
        weight=weight,
        weighted_score=raw_score * weight,
    )


def _substring_values(profile: ColumnProfile) -> list[str]:
    raw_values = profile.canonical_values or {
        str(v).strip().casefold() for v in profile.raw_unique_values if v is not None
    }
    return _prepare_substring_values(raw_values)


def _substring_profile_artifacts(
    profile: ColumnProfile,
    cache: SubstringArtifactsCache | None = None,
) -> _SubstringProfileArtifacts:
    cache_key = id(profile)
    if cache is not None and cache_key in cache.profile_artifacts:
        return cache.profile_artifacts[cache_key]

    values = tuple(_substring_values(profile))
    avg_len = (sum(len(v) for v in values) / len(values)) if values else 0.0
    artifacts = _SubstringProfileArtifacts(values=values, avg_len=avg_len)
    if cache is not None:
        cache.profile_artifacts[cache_key] = artifacts
    return artifacts


def _is_temporal_like_profile(profile: ColumnProfile) -> bool:
    return bool(
        profile.dtype_category == "datetime"
        or profile.semantic_type == "temporal"
        or profile.datetime_parse_rate >= 0.25
        or profile.detected_pattern in {"iso_date", "us_date"}
    )


def is_temporal_like_profile(profile: ColumnProfile) -> bool:
    """True if the column is date/temporal-like (public alias for scorer and tests)."""
    return _is_temporal_like_profile(profile)


def _name_is_index_like(name: str) -> bool:
    stripped = name.strip().lower()
    if stripped in _INDEX_LIKE_TOKENS:
        return True
    tokens = set(_tokenize(name))
    return bool(tokens & _INDEX_LIKE_TOKENS)


def _is_identifier_like_substring_profile(profile: ColumnProfile) -> bool:
    if profile.semantic_type == "identifier":
        return True
    if profile.detected_pattern in {"alphanumeric_code", "numeric_id", "uuid"}:
        return True
    if profile.alphanumeric_mix_rate >= 0.25:
        return True
    return (
        profile.dtype_category == "string"
        and profile.uniqueness_ratio >= 0.75
        and profile.unique_count >= 50
        and profile.datetime_parse_rate < 0.10
    )


def _should_attempt_substring_pair(
    profile_a: ColumnProfile,
    profile_b: ColumnProfile,
    *,
    cache: SubstringArtifactsCache | None = None,
) -> bool:
    if profile_a.dtype_category == "numeric" or profile_b.dtype_category == "numeric":
        return False
    if _is_temporal_like_profile(profile_a) or _is_temporal_like_profile(profile_b):
        return False
    if (
        profile_a.detected_pattern in _SUBSTRING_EXCLUDED_PATTERNS
        or profile_b.detected_pattern in _SUBSTRING_EXCLUDED_PATTERNS
    ):
        return False
    if _name_is_index_like(profile_a.name) or _name_is_index_like(profile_b.name):
        return False

    artifacts_a = _substring_profile_artifacts(profile_a, cache)
    artifacts_b = _substring_profile_artifacts(profile_b, cache)
    if not artifacts_a.values or not artifacts_b.values:
        return False

    if artifacts_a.avg_len <= artifacts_b.avg_len:
        short_profile = profile_a
    else:
        short_profile = profile_b

    if not _is_identifier_like_substring_profile(short_profile):
        return False

    if short_profile.semantic_type != "identifier" and short_profile.unique_count < 50:
        return False

    return True


def _prepare_substring_values(raw_values: Iterable[str]) -> list[str]:
    values = []
    for value in raw_values:
        if not value:
            continue
        if len(value) < _MIN_SUBSTRING_LEN:
            continue
        if _PURE_NUMERIC.fullmatch(value):
            continue
        values.append(value)
    return values


def _short_long_values(values_a: list[str], values_b: list[str]) -> tuple[list[str], list[str]]:
    avg_len_a = sum(len(v) for v in values_a) / len(values_a)
    avg_len_b = sum(len(v) for v in values_b) / len(values_b)
    if avg_len_a <= avg_len_b:
        return values_a, values_b
    return values_b, values_a


def _build_ngram_index(values: list[str], ngram_size: int = _MIN_SUBSTRING_LEN) -> dict[str, set[str]]:
    index: dict[str, set[str]] = {}
    for value in values:
        grams = _ngrams(value, ngram_size)
        for gram in grams:
            index.setdefault(gram, set()).add(value)
    return index


def _contains_substring(short_value: str, gram_index: dict[str, set[str]]) -> bool:
    return bool(_matching_long_candidates(short_value, gram_index))


def _matching_long_candidates(short_value: str, gram_index: dict[str, set[str]]) -> set[str]:
    grams = sorted(
        _ngrams(short_value, _MIN_SUBSTRING_LEN),
        key=lambda gram: len(gram_index.get(gram, ())),
    )
    if not grams:
        return set()

    candidates: set[str] | None = None
    for gram in grams:
        posting = gram_index.get(gram)
        if not posting:
            return set()
        if candidates is None:
            candidates = set(posting)
        else:
            candidates &= posting
        if not candidates:
            return set()

    return {
        candidate
        for candidate in (candidates or ())
        if short_value in candidate
    }


def _ngrams(value: str, ngram_size: int) -> set[str]:
    if len(value) < ngram_size:
        return set()
    return {
        value[i:i + ngram_size]
        for i in range(len(value) - ngram_size + 1)
    }
