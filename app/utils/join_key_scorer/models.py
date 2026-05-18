"""Data models for join key scoring."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set


@dataclass
class ColumnProfile:
    """Profile of a single column's statistical properties."""

    name: str
    dtype_category: str  # "numeric" | "string" | "datetime" | "boolean"
    total_count: int = 0
    null_count: int = 0
    null_rate: float = 0.0
    unique_count: int = 0
    uniqueness_ratio: float = 0.0
    entropy: float = 0.0
    detected_pattern: Optional[str] = None
    pattern_match_rate: float = 0.0
    canonical_values: Set[str] = field(default_factory=set)
    raw_unique_values: Set[str] = field(default_factory=set)
    sample_values: List[Any] = field(default_factory=list)
    is_low_cardinality: bool = False
    semantic_type: str = "unknown"  # "identifier" | "measure" | "dimension" | "temporal" | "unknown"
    semantic_confidence: float = 0.0
    numeric_parse_rate: float = 0.0
    datetime_parse_rate: float = 0.0
    integer_like_rate: float = 0.0
    decimal_like_rate: float = 0.0
    alphanumeric_mix_rate: float = 0.0


@dataclass
class SignalBreakdown:
    """Breakdown of a single scoring signal."""

    signal_name: str
    raw_score: float  # 0.0-1.0
    weight: float
    weighted_score: float


@dataclass
class TrialJoinMetrics:
    """Metrics from a trial join between two columns."""

    match_rate: float = 0.0  # unique-key overlap on smaller side; see min_side_coverage for row coverage
    min_side_coverage: float = 0.0  # min(matched_rows_1/len_1, matched_rows_2/len_2)
    explosion_ratio: float = 1.0
    unmatched_pct: float = 1.0
    one_to_one_ratio: float = 0.0
    left_dup_ratio: float = 0.0
    right_dup_ratio: float = 0.0
    trial_score: float = 0.0


@dataclass
class ScoredJoinKeyCandidate:
    """A scored candidate for joining two DataFrames."""

    df1_columns: List[str]
    df2_columns: List[str]
    is_composite: bool = False
    confidence: float = 0.0
    recommendation: str = "weak"  # "strong" | "moderate" | "weak" | "ambiguous"
    relationship_type: str = "unknown"  # "1:1" | "1:N" | "N:1" | "N:M" | "unknown"
    match_mode: str = "exact"  # "exact" | "substring"
    confidence_margin: float = 0.0
    signals: List[SignalBreakdown] = field(default_factory=list)
    trial_join_metrics: Optional[TrialJoinMetrics] = None
    transforms_needed: List[str] = field(default_factory=list)


@dataclass
class CascadedJoinTier:
    """A single tier in a cascaded join strategy."""

    tier: int
    role: str  # "primary" | "fallback"
    df1_columns: List[str]
    df2_columns: List[str]
    confidence: float
    recommendation: str
    relationship_type: str
    match_mode: str = "exact"  # "exact" | "substring"
    source: str = "ranked_candidate"  # "ranked_candidate" | "synthesized_gap_fallback"
    target_description: str = ""
    transforms_needed: List[str] = field(default_factory=list)
    target_rows_df1: int = 0
    target_rows_df2: int = 0
    eligible_rows_df1: int = 0
    eligible_rows_df2: int = 0
    coverable_rows_df1: int = 0
    coverable_rows_df2: int = 0
    null_gap_rate_df1: float = 0.0
    null_gap_rate_df2: float = 0.0
    incremental_coverage_rate_df1: float = 0.0
    incremental_coverage_rate_df2: float = 0.0
    cumulative_coverage_rate_df1: float = 0.0
    cumulative_coverage_rate_df2: float = 0.0
    warnings: List[str] = field(default_factory=list)


@dataclass
class CascadedJoinStrategy:
    """Ordered multi-tier join strategy for progressive matching."""

    tiers: List[CascadedJoinTier] = field(default_factory=list)
    max_tiers: int = 3
    null_gap_threshold: float = 0.05
    min_incremental_coverage: float = 0.03
    min_confidence: float = 0.35
    predicted_coverage_rate_df1: float = 0.0
    predicted_coverage_rate_df2: float = 0.0
    predicted_orphan_rate_df1: float = 1.0
    predicted_orphan_rate_df2: float = 1.0
    warnings: List[str] = field(default_factory=list)


@dataclass
class JoinKeyScoringResult:
    """Complete result from join key scoring."""

    candidates: List[ScoredJoinKeyCandidate] = field(default_factory=list)
    cascade_strategy: Optional[CascadedJoinStrategy] = None
    column_profiles: Dict[str, ColumnProfile] = field(default_factory=dict)
    df1_columns_analyzed: int = 0
    df2_columns_analyzed: int = 0
    pairs_evaluated: int = 0
    composite_keys_searched: bool = False
    total_possible_pairs: int = 0          # M * N
    prefilter_candidate_pairs: int = 0     # After Layer 1 (0 = pre-filter not used)
    elapsed_seconds: float = 0.0
