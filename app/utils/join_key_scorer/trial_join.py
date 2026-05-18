"""Phase 4: Trial join validation for join key candidates."""

from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

import duckdb
import pandas as pd

from .models import ColumnProfile, TrialJoinMetrics
from .transforms import canonicalize_series

CanonicalKeyCache = Dict[Tuple[str, Tuple[Tuple[str, bool | None], ...]], pd.Series]


def _allow_textual_dates_for_profile(profile: ColumnProfile | None) -> bool | None:
    if profile is None:
        return None
    if profile.dtype_category == "datetime":
        return True
    if profile.semantic_type == "temporal":
        return True
    if profile.datetime_parse_rate >= 0.25:
        return True
    if profile.detected_pattern in {"iso_date", "us_date"}:
        return True
    return False


def _cache_signature(
    cols: Sequence[str],
    profiles: Dict[str, ColumnProfile] | None,
) -> Tuple[Tuple[str, bool | None], ...]:
    signature = []
    for col in cols:
        profile = profiles.get(col) if profiles is not None else None
        signature.append((str(col), _allow_textual_dates_for_profile(profile)))
    return tuple(signature)


def trial_join(
    df1: pd.DataFrame,
    df2: pd.DataFrame,
    df1_cols: List[str],
    df2_cols: List[str],
    *,
    profiles_1: Dict[str, ColumnProfile] | None = None,
    profiles_2: Dict[str, ColumnProfile] | None = None,
    canonical_key_cache: CanonicalKeyCache | None = None,
    side_1: str = "df1",
    side_2: str = "df2",
    key_series_df1: pd.Series | None = None,
    key_series_df2: pd.Series | None = None,
) -> TrialJoinMetrics:
    """Perform a lightweight trial join and compute quality metrics.

    Uses DuckDB for fast in-process SQL aggregation.

    Args:
        df1: First DataFrame.
        df2: Second DataFrame.
        df1_cols: Columns from df1 to join on.
        df2_cols: Columns from df2 to join on.

    Returns:
        TrialJoinMetrics with match quality indicators.
    """
    try:
        len_1 = len(df1)
        len_2 = len(df2)

        if len_1 == 0 or len_2 == 0:
            return TrialJoinMetrics()

        # Build canonical join key columns via vectorized path
        jk1 = key_series_df1
        if jk1 is None:
            jk1 = build_canonical_key_series(
                df1,
                df1_cols,
                profiles=profiles_1,
                cache=canonical_key_cache,
                side=side_1,
            )
        jk2 = key_series_df2
        if jk2 is None:
            jk2 = build_canonical_key_series(
                df2,
                df2_cols,
                profiles=profiles_2,
                cache=canonical_key_cache,
                side=side_2,
            )

        t1 = pd.DataFrame({"_jk_key": jk1})
        t2 = pd.DataFrame({"_jk_key": jk2})

        return _trial_join_duckdb(t1, t2, len_1, len_2)

    except Exception:
        return TrialJoinMetrics()


def _trial_join_duckdb(
    t1: pd.DataFrame, t2: pd.DataFrame, len_1: int, len_2: int
) -> TrialJoinMetrics:
    """Compute all trial-join metrics in a single DuckDB SQL query."""
    conn = duckdb.connect()
    try:
        conn.register("t1", t1)
        conn.register("t2", t2)

        row = conn.execute("""
            WITH
            keys_1 AS (
                SELECT _jk_key AS k, COUNT(*) AS cnt
                FROM t1 WHERE _jk_key IS NOT NULL
                GROUP BY _jk_key
            ),
            keys_2 AS (
                SELECT _jk_key AS k, COUNT(*) AS cnt
                FROM t2 WHERE _jk_key IS NOT NULL
                GROUP BY _jk_key
            ),
            matched AS (
                SELECT k1.k, k1.cnt AS cnt1, k2.cnt AS cnt2
                FROM keys_1 k1 JOIN keys_2 k2 ON k1.k = k2.k
            )
            SELECT
                (SELECT COUNT(*) FROM keys_1) AS unique_keys_1,
                (SELECT COUNT(*) FROM keys_2) AS unique_keys_2,
                COUNT(*) AS matched_key_count,
                COALESCE(SUM(cnt1 * cnt2), 0) AS joined_rows,
                COALESCE(SUM(CASE WHEN cnt1=1 AND cnt2=1 THEN 1 ELSE 0 END), 0) AS one_to_one_count,
                COALESCE(SUM(CASE WHEN cnt1>1 THEN 1 ELSE 0 END), 0) AS left_dup_count,
                COALESCE(SUM(CASE WHEN cnt2>1 THEN 1 ELSE 0 END), 0) AS right_dup_count,
                COALESCE(SUM(cnt1), 0) AS matched_rows_1,
                COALESCE(SUM(cnt2), 0) AS matched_rows_2
            FROM matched
        """).fetchone()
    finally:
        conn.close()

    (
        unique_keys_1, unique_keys_2, matched_key_count,
        joined_rows, one_to_one_count, left_dup_count, right_dup_count,
        matched_rows_1, matched_rows_2,
    ) = row

    if matched_key_count == 0:
        return TrialJoinMetrics(
            match_rate=0.0,
            min_side_coverage=0.0,
            explosion_ratio=0.0,
            unmatched_pct=1.0,
            one_to_one_ratio=0.0,
            trial_score=0.0,
        )

    match_rate = matched_key_count / min(unique_keys_1, unique_keys_2)
    explosion_ratio = joined_rows / max(len_1, len_2) if max(len_1, len_2) > 0 else 0.0

    min_side_coverage = (
        min(matched_rows_1 / len_1, matched_rows_2 / len_2)
        if len_1 > 0 and len_2 > 0
        else 0.0
    )

    total_rows = len_1 + len_2
    unmatched_rows = (len_1 - matched_rows_1) + (len_2 - matched_rows_2)
    unmatched_pct = unmatched_rows / total_rows if total_rows > 0 else 0.0

    one_to_one_ratio = one_to_one_count / matched_key_count
    left_dup_ratio = left_dup_count / matched_key_count
    right_dup_ratio = right_dup_count / matched_key_count

    trial_score = (
        0.40 * min_side_coverage
        + 0.25 * (1.0 - min(max(explosion_ratio - 1.0, 0.0), 1.0))
        + 0.25 * (1.0 - unmatched_pct)
        + 0.10 * one_to_one_ratio
    )

    return TrialJoinMetrics(
        match_rate=match_rate,
        min_side_coverage=min_side_coverage,
        explosion_ratio=explosion_ratio,
        unmatched_pct=unmatched_pct,
        one_to_one_ratio=one_to_one_ratio,
        left_dup_ratio=left_dup_ratio,
        right_dup_ratio=right_dup_ratio,
        trial_score=trial_score,
    )


def classify_relationship(metrics: TrialJoinMetrics) -> str:
    """Classify relationship type from trial join metrics.

    Returns one of: "1:1", "1:N", "N:1", "N:M", "unknown".
    """
    if metrics.match_rate == 0:
        return "unknown"

    if metrics.one_to_one_ratio > 0.9:
        return "1:1"

    left_dup = metrics.left_dup_ratio > 0.1
    right_dup = metrics.right_dup_ratio > 0.1

    if left_dup and right_dup:
        return "N:M"
    if left_dup and not right_dup:
        return "N:1"
    if right_dup and not left_dup:
        return "1:N"

    if metrics.explosion_ratio > 2.0:
        return "N:M"

    return "1:N"


def build_canonical_key_series(
    df: pd.DataFrame,
    cols: Sequence[str],
    *,
    profiles: Dict[str, ColumnProfile] | None = None,
    cache: CanonicalKeyCache | None = None,
    side: str | None = None,
) -> pd.Series:
    """Build a Series of canonical key strings (vectorized).

    For composite keys, columns are concatenated with '|||' separator.
    Rows with any null in the key columns get None.
    """
    cache_key = None
    if cache is not None and side is not None:
        cache_key = (side, _cache_signature(cols, profiles))
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    if len(cols) == 1:
        col = cols[0]
        series = df[col]
        null_mask = series.isna()
        profile = profiles.get(col) if profiles is not None else None
        canonical = canonicalize_series(
            series.fillna(""),
            allow_textual_dates=_allow_textual_dates_for_profile(profile),
        )
        canonical = canonical.where(~null_mask, None)
    else:
        null_mask = df[list(cols)].isna().any(axis=1)
        canonical_parts = [
            build_canonical_key_series(
                df,
                [col],
                profiles=profiles,
                cache=cache,
                side=side,
            )
            for col in cols
        ]
        combined = canonical_parts[0].str.cat(canonical_parts[1:], sep="|||")
        canonical = combined.where(~null_mask, None)

    if cache is not None and cache_key is not None:
        cache[cache_key] = canonical
    return canonical


_build_canonical_key_series = build_canonical_key_series
