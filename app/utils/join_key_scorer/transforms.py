"""Canonical value transforms for join key comparison."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import List

import numpy as np
import pandas as pd

# Pre-compiled patterns
_LEADING_ZEROS = re.compile(r"^0+(\d)")
_CURRENCY = re.compile(r"^[$\u00a3\u20ac\u00a5]?\s*([\d,]+\.?\d*)\s*$")
_PUNCTUATION = re.compile(r"[-_.,]")
_DATE_MDY = re.compile(
    r"^(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})$"
)
_DATE_DMY = re.compile(
    r"^(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})$"
)
_DATE_YMD = re.compile(
    r"^(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})$"
)
_DATE_TEXTUAL = re.compile(
    r"^\d{1,2}-[A-Za-z]{3,9}-\d{2,4}$"
)
_NUMERIC = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_TEXTUAL_DATE_FORMATS = ("%d-%b-%y", "%d-%b-%Y", "%d-%B-%y", "%d-%B-%Y")
_TEXTUAL_DATE_SAMPLE_SIZE = 128


def _strip_whitespace(value: str) -> str:
    return value.strip()


def _casefold(value: str) -> str:
    return value.casefold()


def _remove_punctuation(value: str) -> str:
    return _PUNCTUATION.sub("", value)


def _strip_leading_zeros(value: str) -> str:
    return _LEADING_ZEROS.sub(r"\1", value)


def _normalize_currency(value: str) -> str:
    m = _CURRENCY.match(value.strip())
    if m:
        return m.group(1).replace(",", "")
    return value


_ISO_DATE_WITH_OPTIONAL_TIME = re.compile(
    r"^(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})(?:[tT\s].*)?$"
)


def _strip_iso_calendar_time_suffix(value: str) -> str:
    """Collapse ISO date + optional time/TZ tail to YYYY-MM-DD.

    Aligns ``datetime64`` / CSV exports like ``2025-04-01 00:00:00`` with plain
    ``2025-04-01`` so join keys intersect across pipelines.
    """
    m = _ISO_DATE_WITH_OPTIONAL_TIME.match(value.strip())
    if m:
        return f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"
    return value


def _normalize_date(value: str) -> str:
    value = _strip_iso_calendar_time_suffix(value)
    # Try YYYY-MM-DD / YYYY/MM/DD first
    m = _DATE_YMD.match(value.strip())
    if m:
        y, mo, d = m.group(1), m.group(2).zfill(2), m.group(3).zfill(2)
        return f"{y}-{mo}-{d}"
    # Try MM/DD/YYYY or MM-DD-YYYY (US format)
    m = _DATE_MDY.match(value.strip())
    if m:
        a, b, y = m.group(1), m.group(2), m.group(3)
        mo = a.zfill(2)
        d = b.zfill(2)
        return f"{y}-{mo}-{d}"
    for fmt in _TEXTUAL_DATE_FORMATS:
        try:
            return datetime.strptime(value.strip().title(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return value


def _normalize_numeric(value: str) -> str:
    value = value.strip()
    if not _NUMERIC.match(value):
        return value
    try:
        num = Decimal(value)
    except InvalidOperation:
        return value

    normalized = format(num.normalize(), "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    if normalized in {"", "-0", "+0"}:
        return "0"
    return normalized


def canonicalize(value: str) -> str:
    """Apply all canonical transforms to a value."""
    v = _strip_whitespace(value)
    v = _casefold(v)
    v = _normalize_currency(v)
    v = _normalize_date(v)
    v = _normalize_numeric(v)
    if _NUMERIC.match(v):
        return v
    v = _remove_punctuation(v)
    v = _strip_leading_zeros(v)
    return v


def _format_numeric_value(x: float) -> str:
    """Format a numeric value the same way the scalar path does."""
    try:
        num = Decimal(str(x))
    except InvalidOperation:
        return str(x)
    normalized = format(num.normalize(), "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    if normalized in {"", "-0", "+0"}:
        return "0"
    return normalized


def should_parse_textual_dates(
    s: pd.Series,
    *,
    dtype_category: str | None = None,
    datetime_parse_rate: float | None = None,
) -> bool:
    """Cheap gate for expensive textual-month date parsing."""
    if dtype_category == "datetime":
        return True
    if datetime_parse_rate is not None and datetime_parse_rate >= 0.25:
        return True

    sample = s.dropna()
    if len(sample) == 0:
        return False

    sample = sample.astype(str).str.strip()
    sample = sample[sample != ""].head(_TEXTUAL_DATE_SAMPLE_SIZE)
    if len(sample) == 0:
        return False

    return bool(sample.str.fullmatch(_DATE_TEXTUAL.pattern, na=False).any())


def canonicalize_series(
    s: pd.Series,
    *,
    allow_textual_dates: bool | None = None,
) -> pd.Series:
    """Vectorized canonicalization matching scalar ``canonicalize()`` semantics.

    Applies: strip → lower → currency norm → date norm → numeric norm →
    punctuation removal → leading-zero strip (for non-numeric values).
    """
    v = s.astype(str).str.strip().str.lower()

    # --- ISO date + optional time (datetime64 / CSV) -> YYYY-MM-DD only ---
    iso_extract = v.str.extract(_ISO_DATE_WITH_OPTIONAL_TIME, expand=True)
    iso_mask = iso_extract[0].notna()
    if iso_mask.any():
        y, mo, d = iso_extract.loc[iso_mask, 0], iso_extract.loc[iso_mask, 1], iso_extract.loc[iso_mask, 2]
        v.loc[iso_mask] = y.astype(str).str.zfill(4) + "-" + mo.astype(str).str.zfill(2) + "-" + d.astype(str).str.zfill(2)

    # --- currency normalization ---
    currency_mask = v.str.match(r'^[$\u00a3\u20ac\u00a5]?\s*[\d,]+\.?\d*$', na=False)
    v = v.where(
        ~currency_mask,
        v.str.replace(r'^[$\u00a3\u20ac\u00a5]\s*', '', regex=True)
         .str.replace(',', '', regex=False),
    )

    # --- date normalization (YMD and MDY) ---
    ymd_match = v.str.extract(r'^(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})$', expand=True)
    ymd_mask = ymd_match[0].notna()
    if ymd_mask.any():
        ymd_str = (
            ymd_match[0].str.zfill(4) + '-'
            + ymd_match[1].str.zfill(2) + '-'
            + ymd_match[2].str.zfill(2)
        )
        v = v.where(~ymd_mask, ymd_str)

    mdy_match = v.str.extract(r'^(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})$', expand=True)
    mdy_mask = mdy_match[0].notna() & ~ymd_mask  # don't re-match YMD
    if mdy_mask.any():
        mdy_str = (
            mdy_match[2] + '-'
            + mdy_match[0].str.zfill(2) + '-'
            + mdy_match[1].str.zfill(2)
        )
        v = v.where(~mdy_mask, mdy_str)

    remaining_date_mask = ~(ymd_mask | mdy_mask)
    if remaining_date_mask.any():
        if allow_textual_dates is None:
            allow_textual_dates = should_parse_textual_dates(v.loc[remaining_date_mask])
        if allow_textual_dates:
            textual_date_mask = remaining_date_mask & v.str.fullmatch(_DATE_TEXTUAL.pattern, na=False)
            if textual_date_mask.any():
                textual_input = v.loc[textual_date_mask].str.title()
                unresolved_mask = pd.Series(True, index=textual_input.index)
                normalized_subset = textual_input.str.lower()
                for fmt in _TEXTUAL_DATE_FORMATS:
                    if not unresolved_mask.any():
                        break
                    candidate_input = textual_input.loc[unresolved_mask]
                    parsed = pd.to_datetime(candidate_input, errors="coerce", format=fmt)
                    parsed_mask = parsed.notna()
                    if not parsed_mask.any():
                        continue
                    formatted = parsed.dt.strftime("%Y-%m-%d")
                    normalized_subset.loc[formatted.index] = formatted
                    unresolved_mask.loc[formatted.index] = False
                v.loc[textual_date_mask] = normalized_subset

    # --- numeric normalization ---
    numeric_match_mask = v.str.match(r'^[+-]?\d+(?:\.\d+)?$', na=False)
    if numeric_match_mask.any():
        numeric_subset = v[numeric_match_mask]
        formatted = numeric_subset.map(_format_numeric_value)
        v = v.where(~numeric_match_mask, formatted)

    # --- non-numeric: punctuation removal + leading-zero strip ---
    # Recompute numeric mask after normalization
    is_numeric = v.str.match(r'^[+-]?\d+(?:\.\d+)?$', na=False)
    non_num = ~is_numeric
    if non_num.any():
        cleaned = (
            v.str.replace(r'[-_.,]', '', regex=True)
             .str.replace(r'^0+(\d)', r'\1', regex=True)
        )
        v = v.where(~non_num, cleaned)

    return v


def detect_transforms_needed(raw_values_a: set, raw_values_b: set,
                              canonical_values_a: set, canonical_values_b: set) -> List[str]:
    """Detect which transforms were needed to improve overlap."""
    transforms = []

    # Check if casefolding helped
    lower_a = {v.casefold() if isinstance(v, str) else v for v in raw_values_a}
    lower_b = {v.casefold() if isinstance(v, str) else v for v in raw_values_b}
    raw_overlap = len(raw_values_a & raw_values_b)
    case_overlap = len(lower_a & lower_b)
    if case_overlap > raw_overlap:
        transforms.append("casefold")

    # Check if punctuation removal helped
    canonical_overlap = len(canonical_values_a & canonical_values_b)
    if canonical_overlap > case_overlap:
        # Could be punctuation, leading zeros, currency, or date normalization
        if any(_CURRENCY.match(str(v).strip()) for v in list(raw_values_a)[:20]):
            transforms.append("normalize_currency")
        if any(_LEADING_ZEROS.match(str(v)) for v in list(raw_values_a)[:20]):
            transforms.append("strip_leading_zeros")
        if any(_DATE_MDY.match(str(v).strip()) or _DATE_YMD.match(str(v).strip())
               for v in list(raw_values_a)[:20]):
            transforms.append("normalize_date")
        if not transforms or canonical_overlap > case_overlap + 1:
            transforms.append("remove_punctuation")

    return transforms
