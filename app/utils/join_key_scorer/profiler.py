"""Phase 1: Column profiling for join key scoring."""

from __future__ import annotations

import math
import re
from typing import Dict, Optional

import numpy as np
import pandas as pd
from pandas.api.types import is_bool_dtype, is_datetime64_any_dtype, is_numeric_dtype

from .models import ColumnProfile
from .transforms import canonicalize_series, should_parse_textual_dates

_ROLE_SAMPLE_SIZE = 1000
_ALPHA_RE = re.compile(r"[A-Za-z]")
_DIGIT_RE = re.compile(r"\d")
_DATE_NUMERIC_RE = re.compile(r"^\d{1,4}[-/]\d{1,2}[-/]\d{1,4}(?:[ T].*)?$")
_DATE_TEXTUAL_RE = re.compile(r"^\d{1,2}-[A-Za-z]{3,9}-\d{2,4}$")
_MONTH_NAME_RE = re.compile(
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b",
    re.IGNORECASE,
)


def _clip01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _compute_value_shape_signals(
    series: pd.Series,
    dtype_category: str,
    detected_pattern: Optional[str] = None,
) -> tuple[float, float, float, float, float, float]:
    """Compute data-driven shape signals used for semantic role inference.

    Returns:
        (
            numeric_parse_rate,
            datetime_parse_rate,
            integer_like_rate,
            decimal_like_rate,
            alphanumeric_mix_rate,
            negative_rate,
        )
    """
    non_null = series.dropna()
    if len(non_null) == 0:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0

    sample = non_null.head(_ROLE_SAMPLE_SIZE)

    # Datetime parseability (avoid treating numeric columns as datetime-like).
    if dtype_category == "datetime":
        datetime_parse_rate = 1.0
    elif dtype_category == "numeric":
        datetime_parse_rate = 0.0
    else:
        sample_strings = sample.astype(str).str.strip()
        if _sample_looks_date_like(sample_strings, detected_pattern):
            dt = pd.to_datetime(sample_strings, errors="coerce", format="mixed")
            datetime_parse_rate = float(dt.notna().mean())
        else:
            datetime_parse_rate = 0.0

    # Numeric parseability and numeric-shape traits.
    if dtype_category == "numeric":
        numeric_parse_rate = 1.0
        numeric_values = pd.to_numeric(sample, errors="coerce").dropna()
    elif dtype_category == "datetime":
        numeric_parse_rate = 0.0
        numeric_values = pd.Series(dtype=float)
    else:
        cleaned = (
            sample.astype(str)
            .str.replace(",", "", regex=False)
            .str.replace("$", "", regex=False)
            .str.strip()
        )
        parsed = pd.to_numeric(cleaned, errors="coerce")
        numeric_parse_rate = float(parsed.notna().mean())
        numeric_values = parsed.dropna()

    if len(numeric_values) > 0:
        fractional_part = (numeric_values % 1).abs()
        integer_like_rate = float((fractional_part < 1e-9).mean())
        decimal_like_rate = 1.0 - integer_like_rate
        negative_rate = float((numeric_values < 0).mean())
    else:
        integer_like_rate = 0.0
        decimal_like_rate = 0.0
        negative_rate = 0.0

    # Alphanumeric mixed-token rate is a useful identifier hint.
    str_values = sample.astype(str).str.strip()
    non_empty = str_values[str_values != ""]
    if len(non_empty) > 0:
        has_alpha = non_empty.str.contains(r'[A-Za-z]', regex=True)
        has_digit = non_empty.str.contains(r'\d', regex=True)
        alphanumeric_mix_rate = float((has_alpha & has_digit).mean())
    else:
        alphanumeric_mix_rate = 0.0

    return (
        _clip01(numeric_parse_rate),
        _clip01(datetime_parse_rate),
        _clip01(integer_like_rate),
        _clip01(decimal_like_rate),
        _clip01(alphanumeric_mix_rate),
        _clip01(negative_rate),
    )


def _sample_looks_date_like(
    sample_strings: pd.Series,
    detected_pattern: Optional[str],
) -> bool:
    if detected_pattern in {"iso_date", "us_date"}:
        return True

    non_empty = sample_strings[sample_strings != ""]
    if len(non_empty) == 0:
        return False

    if non_empty.str.fullmatch(_DATE_NUMERIC_RE.pattern, na=False).any():
        return True
    if non_empty.str.fullmatch(_DATE_TEXTUAL_RE.pattern, na=False).any():
        return True

    has_month = non_empty.str.contains(_MONTH_NAME_RE, regex=True, na=False)
    has_digit = non_empty.str.contains(_DIGIT_RE, regex=True, na=False)
    if bool((has_month & has_digit).any()):
        return True

    return False


def _infer_semantic_role(
    dtype_category: str,
    uniqueness_ratio: float,
    unique_count: int,
    is_low_cardinality: bool,
    entropy: float,
    detected_pattern: Optional[str],
    pattern_match_rate: float,
    numeric_parse_rate: float,
    datetime_parse_rate: float,
    integer_like_rate: float,
    decimal_like_rate: float,
    alphanumeric_mix_rate: float,
    negative_rate: float,
) -> tuple[str, float]:
    """Infer semantic role from value statistics rather than column keywords."""
    identifier_pattern = (
        detected_pattern in {"uuid", "numeric_id", "alphanumeric_code", "email", "phone"}
        and pattern_match_rate >= 0.5
    )

    temporal_score = 0.0
    if dtype_category == "datetime":
        temporal_score = 0.95
    temporal_score = max(temporal_score, datetime_parse_rate * 0.95)
    if numeric_parse_rate > 0.95 and integer_like_rate > 0.95:
        temporal_score *= 0.65
    temporal_score = _clip01(temporal_score)

    identifier_score = 0.0
    if uniqueness_ratio >= 0.90:
        identifier_score += 0.45
    elif uniqueness_ratio >= 0.75:
        identifier_score += 0.35
    elif uniqueness_ratio >= 0.50:
        identifier_score += 0.20
    elif uniqueness_ratio >= 0.25 and uniqueness_ratio < 0.50:
        # ERP / SAP-style "Reference" columns: many repeated keys but still
        # dozens of distinct heterogeneous codes; _detect_pattern rarely fits
        # (mixed "OUTGOING PAYMENT", "DS/CIW-24/01", "BEN-U-3002848087", etc.).
        if (
            dtype_category == "string"
            and alphanumeric_mix_rate >= 0.45
            and entropy >= 0.75
        ):
            identifier_score += 0.22

    if identifier_pattern:
        identifier_score += 0.25
    if alphanumeric_mix_rate >= 0.30:
        identifier_score += 0.15
    if dtype_category == "string" and entropy >= 0.85:
        identifier_score += 0.10
    if numeric_parse_rate > 0.95 and integer_like_rate > 0.95 and uniqueness_ratio >= 0.70:
        identifier_score += 0.15
    if decimal_like_rate < 0.05 and integer_like_rate > 0.95:
        identifier_score += 0.10
    if is_low_cardinality:
        identifier_score -= 0.30
    if temporal_score >= 0.75:
        identifier_score -= 0.40
    identifier_score = _clip01(identifier_score)

    measure_score = 0.0
    if dtype_category == "numeric":
        measure_score += 0.55
    elif numeric_parse_rate > 0.95:
        measure_score += 0.35
    elif numeric_parse_rate > 0.60:
        measure_score += 0.20

    if decimal_like_rate > 0.10:
        measure_score += 0.20
    if negative_rate > 0.01:
        measure_score += 0.05
    if uniqueness_ratio < 0.15 and unique_count >= 10:
        measure_score += 0.10
    # High-uniqueness numeric columns are more likely IDs than amounts
    if uniqueness_ratio > 0.85 and dtype_category == "numeric":
        measure_score -= 0.15
    if is_low_cardinality:
        measure_score -= 0.20
    if identifier_pattern:
        measure_score -= 0.20
    if identifier_score > 0.65:
        measure_score -= 0.25
    if temporal_score >= 0.75:
        measure_score -= 0.35
    measure_score = _clip01(measure_score)

    dimension_score = 0.0
    if is_low_cardinality:
        dimension_score += 0.60
    if uniqueness_ratio < 0.20:
        dimension_score += 0.20
    if entropy < 0.50:
        dimension_score += 0.20
    if uniqueness_ratio > 0.60:
        dimension_score -= 0.25
    if temporal_score >= 0.75:
        dimension_score -= 0.20
    if identifier_score > 0.60:
        dimension_score -= 0.20
    dimension_score = _clip01(dimension_score)

    role_scores = {
        "identifier": identifier_score,
        "measure": measure_score,
        "dimension": dimension_score,
        "temporal": temporal_score,
    }
    role, confidence = max(role_scores.items(), key=lambda item: item[1])

    second_best = sorted(role_scores.values(), reverse=True)[1]
    if confidence < 0.45:
        return "unknown", confidence
    if (confidence - second_best) < 0.08 and confidence < 0.65:
        return "unknown", confidence
    return role, confidence

# Pattern library for structural detection
_PATTERNS = {
    "uuid": re.compile(
        r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
    ),
    "email": re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
    "numeric_id": re.compile(r"^\d+$"),
    "iso_date": re.compile(r"^\d{4}-\d{2}-\d{2}"),
    "us_date": re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"),
    "phone": re.compile(r"^[\+]?[\d\s\-\(\)]{7,15}$"),
    "currency": re.compile(r"^[$\u00a3\u20ac\u00a5]?\s*[\d,]+\.?\d*$"),
    "alphanumeric_code": re.compile(r"^[A-Za-z]{1,5}[\-_]?\d{2,}$"),
}

# Minimum sample size for pattern detection
_PATTERN_SAMPLE_SIZE = 100


def _detect_dtype_category(series: pd.Series) -> str:
    """Detect logical data type category."""
    if is_datetime64_any_dtype(series):
        return "datetime"
    if is_bool_dtype(series):
        return "boolean"
    if is_numeric_dtype(series):
        return "numeric"
    return "string"


def _compute_entropy(series: pd.Series) -> float:
    """Compute normalized Shannon entropy of a series."""
    value_counts = series.dropna().value_counts()
    n = value_counts.sum()
    if n == 0:
        return 0.0

    unique_count = len(value_counts)
    if unique_count <= 1:
        return 0.0

    probs = value_counts / n
    probs_array = probs.values
    raw_entropy = -float(np.sum(probs_array * np.log2(probs_array)))
    max_entropy = math.log2(unique_count)

    if max_entropy == 0:
        return 0.0
    return raw_entropy / max_entropy


def _detect_pattern(series: pd.Series) -> tuple[Optional[str], float]:
    """Detect structural pattern in string values.

    Returns (pattern_name, match_rate) or (None, 0.0).
    """
    non_null = series.dropna().astype(str)
    if len(non_null) == 0:
        return None, 0.0

    sample = non_null.head(_PATTERN_SAMPLE_SIZE)
    sample_size = len(sample)

    best_pattern = None
    best_rate = 0.0

    stripped = sample.str.strip()
    for pattern_name, regex in _PATTERNS.items():
        rate = float(stripped.str.fullmatch(regex.pattern).mean())
        if rate > best_rate:
            best_rate = rate
            best_pattern = pattern_name

    if best_rate < 0.2:
        return None, 0.0

    return best_pattern, best_rate


def profile_column(series: pd.Series, col_name: str) -> ColumnProfile:
    """Profile a single column for join key scoring.

    Args:
        series: The pandas Series to profile.
        col_name: Column name.

    Returns:
        ColumnProfile with computed statistics.
    """
    total_count = len(series)
    null_count = int(series.isna().sum())
    null_rate = null_count / total_count if total_count > 0 else 0.0

    non_null = series.dropna()
    unique_count = int(non_null.nunique())
    non_null_count = len(non_null)
    uniqueness_ratio = unique_count / non_null_count if non_null_count > 0 else 0.0

    dtype_category = _detect_dtype_category(series)
    entropy = _compute_entropy(series)

    # Pattern detection (on string representation)
    detected_pattern, pattern_match_rate = _detect_pattern(series)

    (
        numeric_parse_rate,
        datetime_parse_rate,
        integer_like_rate,
        decimal_like_rate,
        alphanumeric_mix_rate,
        negative_rate,
    ) = _compute_value_shape_signals(series, dtype_category, detected_pattern)

    # Build canonical and raw value sets after we know whether textual-month
    # parsing is likely to matter for this column.
    str_values = non_null.astype(str)
    raw_unique = set(str_values.unique())
    unique_series = pd.Series(list(raw_unique))
    canonical_values = set(
        canonicalize_series(
            unique_series,
            allow_textual_dates=should_parse_textual_dates(
                series,
                dtype_category=dtype_category,
                datetime_parse_rate=datetime_parse_rate,
            ),
        )
    )

    # Sample values (up to 10)
    sample_values = list(non_null.head(10))

    # Low cardinality flag
    is_low_cardinality = uniqueness_ratio < 0.05 or unique_count < 10

    semantic_type, semantic_confidence = _infer_semantic_role(
        dtype_category=dtype_category,
        uniqueness_ratio=uniqueness_ratio,
        unique_count=unique_count,
        is_low_cardinality=is_low_cardinality,
        entropy=entropy,
        detected_pattern=detected_pattern,
        pattern_match_rate=pattern_match_rate,
        numeric_parse_rate=numeric_parse_rate,
        datetime_parse_rate=datetime_parse_rate,
        integer_like_rate=integer_like_rate,
        decimal_like_rate=decimal_like_rate,
        alphanumeric_mix_rate=alphanumeric_mix_rate,
        negative_rate=negative_rate,
    )

    return ColumnProfile(
        name=col_name,
        dtype_category=dtype_category,
        total_count=total_count,
        null_count=null_count,
        null_rate=null_rate,
        unique_count=unique_count,
        uniqueness_ratio=uniqueness_ratio,
        entropy=entropy,
        detected_pattern=detected_pattern,
        pattern_match_rate=pattern_match_rate,
        canonical_values=canonical_values,
        raw_unique_values=raw_unique,
        sample_values=sample_values,
        is_low_cardinality=is_low_cardinality,
        semantic_type=semantic_type,
        semantic_confidence=semantic_confidence,
        numeric_parse_rate=numeric_parse_rate,
        datetime_parse_rate=datetime_parse_rate,
        integer_like_rate=integer_like_rate,
        decimal_like_rate=decimal_like_rate,
        alphanumeric_mix_rate=alphanumeric_mix_rate,
    )


def profile_dataframe(df: pd.DataFrame) -> Dict[str, ColumnProfile]:
    """Profile all columns in a DataFrame.

    Args:
        df: DataFrame to profile.

    Returns:
        Dict mapping column name to ColumnProfile.
    """
    profiles = {}
    for col in df.columns:
        try:
            profiles[col] = profile_column(df[col], col)
        except Exception:
            # Non-critical: skip columns that fail profiling
            profiles[col] = ColumnProfile(name=col, dtype_category="string")
    return profiles
