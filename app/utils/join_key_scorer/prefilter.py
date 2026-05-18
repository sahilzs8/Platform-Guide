"""Layer 1 pre-filter: candidate pair generation for join key scoring.

Reduces O(M*N) pair complexity by generating candidate pairs using
the UNION of five blocking strategies.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Dict, Set, Tuple

from .models import ColumnProfile
from .signals import (
    SubstringArtifactsCache,
    _is_identifier_like_substring_profile,
    _is_temporal_like_profile,
    _name_is_index_like,
    substring_containment,
)

PREFILTER_MIN_PAIRS = 200  # Skip pre-filtering below this threshold

_TOKEN_SPLIT = re.compile(r"[_\-\s.]+")


def _tokenize_col_name(name: str) -> Set[str]:
    """Split column name into lowercase tokens (same logic as signals._tokenize)."""
    s = re.sub(r"([a-z])([A-Z])", r"\1_\2", name)
    return {t.lower() for t in _TOKEN_SPLIT.split(s) if t}


def _value_overlap_pairs(
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
) -> Set[Tuple[str, str]]:
    """Pairs sharing at least one canonical value via inverted index."""
    # Build inverted index from df1: canonical_value -> set of column names
    value_to_cols1: Dict[str, Set[str]] = defaultdict(set)
    for col_name, prof in profiles_1.items():
        for val in prof.canonical_values:
            value_to_cols1[val].add(col_name)

    # Probe with df2 canonical values
    pairs: Set[Tuple[str, str]] = set()
    for col_name, prof in profiles_2.items():
        matched_cols1: Set[str] = set()
        for val in prof.canonical_values:
            if val in value_to_cols1:
                matched_cols1.update(value_to_cols1[val])
        for col1 in matched_cols1:
            pairs.add((col1, col_name))

    return pairs


def _name_token_pairs(
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
) -> Set[Tuple[str, str]]:
    """Pairs sharing at least one column name token."""
    # Build inverted token index from df1
    token_to_cols1: Dict[str, Set[str]] = defaultdict(set)
    for col_name in profiles_1:
        for token in _tokenize_col_name(col_name):
            token_to_cols1[token].add(col_name)

    # Probe with df2 column name tokens
    pairs: Set[Tuple[str, str]] = set()
    for col_name in profiles_2:
        matched_cols1: Set[str] = set()
        for token in _tokenize_col_name(col_name):
            if token in token_to_cols1:
                matched_cols1.update(token_to_cols1[token])
        for col1 in matched_cols1:
            pairs.add((col1, col_name))

    return pairs


def _pattern_pairs(
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
) -> Set[Tuple[str, str]]:
    """Cross-product of columns sharing the same non-None detected_pattern."""
    pattern_to_cols1: Dict[str, list] = defaultdict(list)
    for col_name, prof in profiles_1.items():
        if prof.detected_pattern is not None:
            pattern_to_cols1[prof.detected_pattern].append(col_name)

    pairs: Set[Tuple[str, str]] = set()
    for col_name, prof in profiles_2.items():
        if prof.detected_pattern is not None and prof.detected_pattern in pattern_to_cols1:
            for col1 in pattern_to_cols1[prof.detected_pattern]:
                pairs.add((col1, col_name))

    return pairs


def _identifier_pairs(
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
) -> Set[Tuple[str, str]]:
    """Cross-product of columns both classified as identifiers."""
    id_cols1 = [name for name, prof in profiles_1.items() if prof.semantic_type == "identifier"]
    id_cols2 = [name for name, prof in profiles_2.items() if prof.semantic_type == "identifier"]

    pairs: Set[Tuple[str, str]] = set()
    for col1 in id_cols1:
        for col2 in id_cols2:
            pairs.add((col1, col2))

    return pairs


def _substring_candidate_columns(
    profiles: Dict[str, ColumnProfile],
) -> list[tuple[str, ColumnProfile]]:
    return [
        (name, prof)
        for name, prof in profiles.items()
        if prof.dtype_category != "numeric"
        and not _is_temporal_like_profile(prof)
        and prof.detected_pattern not in {"email", "phone"}
        and not _name_is_index_like(name)
        and (
            _is_identifier_like_substring_profile(prof)
            or (
                prof.dtype_category == "string"
                and prof.alphanumeric_mix_rate > 0.10
                and prof.unique_count >= 50
                and not prof.is_low_cardinality
            )
        )
    ]


def _substring_pairs(
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
    *,
    min_score: float = 0.50,
    substring_cache: SubstringArtifactsCache | None = None,
) -> Set[Tuple[str, str]]:
    """Pairs linked by embedded substring containment."""
    candidates_1 = _substring_candidate_columns(profiles_1)
    candidates_2 = _substring_candidate_columns(profiles_2)

    pairs: Set[Tuple[str, str]] = set()
    for col1, prof1 in candidates_1:
        for col2, prof2 in candidates_2:
            if substring_containment(prof1, prof2, cache=substring_cache) >= min_score:
                pairs.add((col1, col2))
    return pairs


def generate_candidate_pairs(
    profiles_1: Dict[str, ColumnProfile],
    profiles_2: Dict[str, ColumnProfile],
    *,
    substring_cache: SubstringArtifactsCache | None = None,
) -> Set[Tuple[str, str]]:
    """Generate candidate column pairs using multi-strategy union.

    A pair (col1, col2) is included if ANY of the five strategies selects it:
    1. Shared canonical values (inverted index)
    2. Shared column name tokens
    3. Same detected pattern
    4. Both are identifiers
    5. One side embeds the other as a substring

    Returns:
        Set of (df1_column, df2_column) tuples.
    """
    candidates: Set[Tuple[str, str]] = set()
    candidates |= _value_overlap_pairs(profiles_1, profiles_2)
    candidates |= _name_token_pairs(profiles_1, profiles_2)
    candidates |= _pattern_pairs(profiles_1, profiles_2)
    candidates |= _identifier_pairs(profiles_1, profiles_2)
    candidates |= _substring_pairs(
        profiles_1,
        profiles_2,
        substring_cache=substring_cache,
    )
    return candidates
