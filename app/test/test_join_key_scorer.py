"""Tests for the statistical join key scorer."""

from functools import lru_cache
from pathlib import Path

import app.utils.join_key_scorer.cascade as cascade_module
import app.utils.join_key_scorer.signals as signals_module
import app.utils.join_key_scorer.trial_join as trial_join_module
import pandas as pd
import pytest

from app.utils.join_key_scorer import (
    format_hints,
    format_multijoin_plan,
    format_plan,
    JoinKeyScoringResult,
    score_join_keys,
)
from app.utils.join_key_scorer.models import (
    CascadedJoinStrategy,
    CascadedJoinTier,
    ColumnProfile,
    TrialJoinMetrics,
)
from app.utils.join_key_scorer.models import ScoredJoinKeyCandidate
from app.utils.join_key_scorer.cascade import build_cascade_strategy
from app.utils.join_key_scorer.transforms import canonicalize, canonicalize_series, detect_transforms_needed
from app.utils.join_key_scorer.profiler import profile_column, profile_dataframe
from app.utils.join_key_scorer.signals import (
    SubstringArtifactsCache,
    name_similarity,
    value_overlap_jaccard,
    directional_containment,
    pattern_match,
    cardinality_compatibility,
    entropy_penalty,
    type_compatibility,
    null_profile_compatibility,
    transform_aware_match,
    semantic_role_penalty,
    substring_containment,
    score_pair,
)
from app.utils.join_key_scorer.trial_join import trial_join, classify_relationship
from app.utils.join_key_scorer.scorer import is_temporal_only_single_column_candidate
from app.utils.join_key_scorer.prefilter import (
    generate_candidate_pairs,
    PREFILTER_MIN_PAIRS,
    _value_overlap_pairs,
    _name_token_pairs,
    _pattern_pairs,
    _identifier_pairs,
    _substring_candidate_columns,
    _substring_pairs,
)
from app.utils.join_key_scorer.prompt_formatter import format_hints as fmt_hints, format_plan


# --- Transform Tests ---

class TestCanonicalTransforms:
    def test_casefold(self):
        assert canonicalize("HELLO") == "hello"

    def test_strip_whitespace(self):
        assert canonicalize("  hello  ") == "hello"

    def test_remove_punctuation(self):
        assert canonicalize("hello-world") == "helloworld"
        assert canonicalize("hello_world") == "helloworld"

    def test_strip_leading_zeros(self):
        assert canonicalize("007") == "7"
        assert canonicalize("0100") == "100"

    def test_currency(self):
        assert canonicalize("$1,234.56") == "1234.56"

    def test_date_normalization(self):
        result = canonicalize("2024-01-15")
        assert "2024" in result
        assert "01" in result
        assert "15" in result

    def test_textual_date_normalization(self):
        assert canonicalize("01-Apr-25") == "20250401"

    def test_numeric_decimal_preserved(self):
        assert canonicalize("1.0") == "1"
        assert canonicalize("1.25") == "1.25"

    def test_empty_string(self):
        assert canonicalize("") == ""


# --- Profiler Tests ---

class TestProfiler:
    def test_profile_numeric_column(self):
        s = pd.Series([1, 2, 3, 4, 5, None], name="num")
        profile = profile_column(s, "num")
        assert profile.dtype_category == "numeric"
        assert profile.total_count == 6
        assert profile.null_count == 1
        assert profile.unique_count == 5
        assert profile.uniqueness_ratio == 1.0  # 5 unique out of 5 non-null

    def test_profile_string_column(self):
        s = pd.Series(["a", "b", "c", "a", "b"], name="cat")
        profile = profile_column(s, "cat")
        assert profile.dtype_category == "string"
        assert profile.unique_count == 3
        assert profile.is_low_cardinality  # 3 unique < 10 threshold

    def test_profile_low_cardinality(self):
        s = pd.Series(["yes", "no"] * 50, name="flag")
        profile = profile_column(s, "flag")
        assert profile.is_low_cardinality  # 2 unique values < 10

    def test_profile_uuid_pattern(self):
        uuids = [f"550e8400-e29b-41d4-a716-44665544000{i}" for i in range(10)]
        s = pd.Series(uuids, name="id")
        profile = profile_column(s, "id")
        assert profile.detected_pattern == "uuid"
        assert profile.pattern_match_rate > 0.5

    def test_profile_dataframe(self):
        df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        profiles = profile_dataframe(df)
        assert "a" in profiles
        assert "b" in profiles
        assert profiles["a"].dtype_category == "numeric"
        assert profiles["b"].dtype_category == "string"

    def test_profile_all_null(self):
        s = pd.Series([None, None, None], name="empty")
        profile = profile_column(s, "empty")
        assert profile.null_rate == 1.0
        assert profile.unique_count == 0

    def test_profile_column_skips_datetime_parse_for_non_date_strings(self, monkeypatch):
        calls = 0
        original = pd.to_datetime

        def wrapped(*args, **kwargs):
            nonlocal calls
            calls += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(pd, "to_datetime", wrapped)

        values = pd.Series([f"TXN-{i:05d}" for i in range(200)], name="txn_ref")
        profile = profile_column(values, "txn_ref")

        assert profile.datetime_parse_rate == 0.0
        assert calls == 0


# --- Signal Tests ---

class TestNameSimilarity:
    def test_exact_match(self):
        assert name_similarity("order_id", "order_id") == 1.0

    def test_case_insensitive(self):
        assert name_similarity("OrderID", "orderid") == 1.0

    def test_similar_names(self):
        score = name_similarity("order_id", "OrderID")
        assert score > 0.5

    def test_synonym_bonus(self):
        score = name_similarity("customer_id", "client_id")
        assert score >= 0.5  # synonym bonus should help

    def test_unrelated_names(self):
        score = name_similarity("amount", "status")
        assert score < 0.5


class TestValueOverlapJaccard:
    def test_identical_sets(self):
        a = ColumnProfile(name="a", dtype_category="string",
                         canonical_values={"1", "2", "3"})
        b = ColumnProfile(name="b", dtype_category="string",
                         canonical_values={"1", "2", "3"})
        assert value_overlap_jaccard(a, b) == 1.0

    def test_no_overlap(self):
        a = ColumnProfile(name="a", dtype_category="string",
                         canonical_values={"1", "2"})
        b = ColumnProfile(name="b", dtype_category="string",
                         canonical_values={"3", "4"})
        assert value_overlap_jaccard(a, b) == 0.0

    def test_partial_overlap(self):
        a = ColumnProfile(name="a", dtype_category="string",
                         canonical_values={"1", "2", "3"})
        b = ColumnProfile(name="b", dtype_category="string",
                         canonical_values={"2", "3", "4"})
        score = value_overlap_jaccard(a, b)
        assert 0.4 < score < 0.6  # 2/4 = 0.5

    def test_empty_sets(self):
        a = ColumnProfile(name="a", dtype_category="string", canonical_values=set())
        b = ColumnProfile(name="b", dtype_category="string", canonical_values=set())
        assert value_overlap_jaccard(a, b) == 0.0


class TestDirectionalContainment:
    def test_subset(self):
        a = ColumnProfile(name="a", dtype_category="string",
                         canonical_values={"1", "2"})
        b = ColumnProfile(name="b", dtype_category="string",
                         canonical_values={"1", "2", "3", "4"})
        score = directional_containment(a, b)
        assert score == 1.0  # A is fully contained in B


class TestPatternMatch:
    def test_same_pattern(self):
        a = ColumnProfile(name="a", dtype_category="string",
                         detected_pattern="uuid", pattern_match_rate=0.9)
        b = ColumnProfile(name="b", dtype_category="string",
                         detected_pattern="uuid", pattern_match_rate=0.8)
        assert pattern_match(a, b) == 1.0

    def test_different_patterns(self):
        a = ColumnProfile(name="a", dtype_category="string",
                         detected_pattern="uuid", pattern_match_rate=0.9)
        b = ColumnProfile(name="b", dtype_category="string",
                         detected_pattern="email", pattern_match_rate=0.8)
        assert pattern_match(a, b) == 0.0

    def test_no_patterns(self):
        a = ColumnProfile(name="a", dtype_category="string")
        b = ColumnProfile(name="b", dtype_category="string")
        assert pattern_match(a, b) == 0.5


class TestEntropyPenalty:
    def test_both_low(self):
        a = ColumnProfile(name="a", dtype_category="string", entropy=0.2)
        b = ColumnProfile(name="b", dtype_category="string", entropy=0.1)
        assert entropy_penalty(a, b) == 0.1

    def test_one_low(self):
        a = ColumnProfile(name="a", dtype_category="string", entropy=0.4)
        b = ColumnProfile(name="b", dtype_category="string", entropy=0.9)
        assert entropy_penalty(a, b) == 0.5

    def test_both_high(self):
        a = ColumnProfile(name="a", dtype_category="string", entropy=0.8)
        b = ColumnProfile(name="b", dtype_category="string", entropy=0.9)
        assert entropy_penalty(a, b) == 1.0


class TestNullProfileCompatibility:
    def test_similar_null_rates(self):
        a = ColumnProfile(name="a", dtype_category="string", null_rate=0.05)
        b = ColumnProfile(name="b", dtype_category="string", null_rate=0.06)
        assert null_profile_compatibility(a, b) == 1.0

    def test_different_null_rates(self):
        a = ColumnProfile(name="a", dtype_category="string", null_rate=0.0)
        b = ColumnProfile(name="b", dtype_category="string", null_rate=0.5)
        assert null_profile_compatibility(a, b) == 0.1


class TestScorePair:
    def test_returns_score_and_breakdowns(self):
        s1 = pd.Series(["a", "b", "c"])
        s2 = pd.Series(["a", "b", "d"])
        p1 = profile_column(s1, "col_a")
        p2 = profile_column(s2, "col_a")
        score, breakdowns = score_pair(p1, p2, s1, s2)
        assert 0.0 <= score <= 1.0
        assert len(breakdowns) == 12  # 12 signals

    def test_transform_aware_match_uses_raw_values(self):
        p1 = ColumnProfile(
            name="order_id",
            dtype_category="string",
            raw_unique_values={"ORD-001", "ORD-002"},
            canonical_values={"ord001", "ord002"},
        )
        p2 = ColumnProfile(
            name="OrderID",
            dtype_category="string",
            raw_unique_values={"ord001", "ord002"},
            canonical_values={"ord001", "ord002"},
        )
        _, breakdowns = score_pair(p1, p2, pd.Series(["ORD-001"]), pd.Series(["ord001"]))
        transform_signal = next(
            b.raw_score for b in breakdowns if b.signal_name == "transform_aware_match"
        )
        assert transform_signal > 0.5


# --- Trial Join Tests ---

class TestTrialJoin:
    def test_perfect_join(self):
        df1 = pd.DataFrame({"id": [1, 2, 3], "val": ["a", "b", "c"]})
        df2 = pd.DataFrame({"id": [1, 2, 3], "val": ["x", "y", "z"]})
        metrics = trial_join(df1, df2, ["id"], ["id"])
        assert metrics.match_rate == 1.0
        assert metrics.one_to_one_ratio == 1.0
        assert metrics.trial_score > 0.8

    def test_no_match(self):
        df1 = pd.DataFrame({"id": [1, 2, 3]})
        df2 = pd.DataFrame({"id": [4, 5, 6]})
        metrics = trial_join(df1, df2, ["id"], ["id"])
        assert metrics.match_rate == 0.0
        assert metrics.trial_score == 0.0

    def test_partial_match(self):
        df1 = pd.DataFrame({"id": [1, 2, 3, 4]})
        df2 = pd.DataFrame({"id": [3, 4, 5, 6]})
        metrics = trial_join(df1, df2, ["id"], ["id"])
        assert 0.0 < metrics.match_rate < 1.0

    def test_classify_one_to_one(self):
        metrics = TrialJoinMetrics(
            match_rate=1.0, explosion_ratio=1.0,
            unmatched_pct=0.0, one_to_one_ratio=0.95
        )
        assert classify_relationship(metrics) == "1:1"

    def test_classify_n_to_m(self):
        metrics = TrialJoinMetrics(
            match_rate=0.8, explosion_ratio=3.0,
            unmatched_pct=0.1, one_to_one_ratio=0.1
        )
        assert classify_relationship(metrics) == "N:M"

    def test_classify_n_to_one(self):
        df1 = pd.DataFrame({"id": [1, 1, 2, 2]})
        df2 = pd.DataFrame({"id": [1, 2]})
        metrics = trial_join(df1, df2, ["id"], ["id"])
        assert classify_relationship(metrics) == "N:1"

    def test_null_keys_do_not_match(self):
        df1 = pd.DataFrame({"id": [None, None, 1]})
        df2 = pd.DataFrame({"id": [None, None, 2]})
        metrics = trial_join(df1, df2, ["id"], ["id"])
        assert metrics.match_rate == 0.0
        assert metrics.trial_score == 0.0

    def test_empty_dataframes(self):
        df1 = pd.DataFrame({"id": []})
        df2 = pd.DataFrame({"id": []})
        metrics = trial_join(df1, df2, ["id"], ["id"])
        assert metrics.match_rate == 0.0


# --- Integration Tests ---

class TestScoreJoinKeys:
    def test_obvious_join_key(self):
        """Two DataFrames with an obvious join key should score high."""
        df1 = pd.DataFrame({
            "order_id": [f"ORD-{i:04d}" for i in range(100)],
            "amount": [float(i * 10) for i in range(100)],
            "status": ["active"] * 50 + ["inactive"] * 50,
        })
        df2 = pd.DataFrame({
            "OrderID": [f"ORD-{i:04d}" for i in range(100)],
            "total": [float(i * 10 + 1) for i in range(100)],
            "type": ["A"] * 30 + ["B"] * 70,
        })
        result = score_join_keys(df1, df2)
        assert len(result.candidates) > 0
        top = result.candidates[0]
        assert top.confidence > 0.5
        # Should identify order_id <-> OrderID
        assert "order_id" in top.df1_columns or "OrderID" in top.df2_columns

    def test_empty_dataframes(self):
        df1 = pd.DataFrame()
        df2 = pd.DataFrame()
        result = score_join_keys(df1, df2)
        assert len(result.candidates) == 0

    def test_single_column_dataframes(self):
        df1 = pd.DataFrame({"id": [1, 2, 3]})
        df2 = pd.DataFrame({"id": [1, 2, 3]})
        result = score_join_keys(df1, df2)
        assert len(result.candidates) == 1

    def test_no_viable_join_key(self):
        """DataFrames with no overlapping values should score low."""
        df1 = pd.DataFrame({
            "col_a": list(range(50)),
            "col_b": ["x"] * 50,
        })
        df2 = pd.DataFrame({
            "col_c": list(range(50, 100)),
            "col_d": ["y"] * 50,
        })
        result = score_join_keys(df1, df2)
        if result.candidates:
            assert result.candidates[0].recommendation != "strong"

    def test_result_metadata(self):
        df1 = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
        df2 = pd.DataFrame({"c": [1, 2], "d": [5, 6]})
        result = score_join_keys(df1, df2)
        assert result.df1_columns_analyzed == 2
        assert result.df2_columns_analyzed == 2
        assert result.pairs_evaluated == 4
        assert result.elapsed_seconds >= 0
        assert result.cascade_strategy is not None

    def test_zero_evidence_generic_ids_are_demoted_below_reference_like_identifiers(self):
        n = 200
        df1 = pd.DataFrame(
            {
                "id": list(range(1, n + 1)),
                "reference_id": [f"OMSREF{i:05d}" for i in range(1, n + 1)],
            }
        )
        df2 = pd.DataFrame(
            {
                "event_id": list(range(10_001, 10_001 + n)),
                "merchant_reference_id": [f"CASHREF{i:05d}" for i in range(1, n + 1)],
            }
        )

        result = score_join_keys(df1, df2)

        top = result.candidates[0]
        assert top.df1_columns == ["reference_id"]
        assert top.df2_columns == ["merchant_reference_id"]

        generic_pair = next(
            candidate
            for candidate in result.candidates
            if candidate.df1_columns == ["id"] and candidate.df2_columns == ["event_id"]
        )
        assert generic_pair.confidence < top.confidence
        assert generic_pair.confidence < 0.30

    def test_composite_key_detected_when_single_keys_non_unique(self):
        rows_1 = []
        rows_2 = []
        for i in range(40):
            order_id = f"O{i:03d}"
            for line_num in [1, 2]:
                rows_1.append((order_id, line_num, f"A-{i}-{line_num}"))
                rows_2.append((order_id, line_num, f"B-{i}-{line_num}"))

        df1 = pd.DataFrame(rows_1, columns=["order_id", "line_num", "x"])
        df2 = pd.DataFrame(rows_2, columns=["OrderID", "LineNum", "y"])

        result = score_join_keys(df1, df2)
        composites = [c for c in result.candidates if c.is_composite]
        assert composites
        top_composite = composites[0]
        assert top_composite.df1_columns == ["order_id", "line_num"]
        assert top_composite.df2_columns == ["OrderID", "LineNum"]

    def test_low_cardinality_many_to_many_is_dampened(self):
        customer_ids = [f"CUST{i:04d}" for i in range(150)]
        countries = (["US", "CA", "MX"] * 50)[:150]
        df1 = pd.DataFrame({
            "customer_id": customer_ids,
            "country": countries,
        })
        df2 = pd.DataFrame({
            "client_id": customer_ids,
            "country_code": countries,
        })

        result = score_join_keys(df1, df2)
        assert result.candidates[0].df1_columns == ["customer_id"]
        assert result.candidates[0].df2_columns == ["client_id"]

        country_candidate = next(
            c
            for c in result.candidates
            if c.df1_columns == ["country"] and c.df2_columns == ["country_code"]
        )
        assert country_candidate.recommendation != "strong"


# --- Prompt Formatter Tests ---

class TestPromptFormatter:
    def test_empty_result(self):
        result = JoinKeyScoringResult()
        assert format_hints(result) == ""

    def test_formats_candidates(self):
        from app.utils.join_key_scorer.models import ScoredJoinKeyCandidate, SignalBreakdown
        candidate = ScoredJoinKeyCandidate(
            df1_columns=["order_id"],
            df2_columns=["OrderID"],
            confidence=0.91,
            recommendation="strong",
            relationship_type="1:1",
            confidence_margin=0.24,
            signals=[
                SignalBreakdown("name_similarity", 0.95, 0.18, 0.171),
            ],
            trial_join_metrics=TrialJoinMetrics(
                match_rate=0.94, explosion_ratio=1.0,
                unmatched_pct=0.03, one_to_one_ratio=0.98
            ),
            transforms_needed=["casefold"],
        )
        result = JoinKeyScoringResult(candidates=[candidate])
        hints = format_hints(result)
        assert "Join Key Analysis" in hints
        assert "order_id" in hints
        assert "OrderID" in hints
        assert "STRONG" in hints
        assert "casefold" in hints

    def test_composite_formatting(self):
        from app.utils.join_key_scorer.models import ScoredJoinKeyCandidate
        candidate = ScoredJoinKeyCandidate(
            df1_columns=["order_id", "line_num"],
            df2_columns=["OrderID", "LineNum"],
            is_composite=True,
            confidence=0.82,
            recommendation="strong",
        )
        result = JoinKeyScoringResult(candidates=[candidate])
        hints = format_hints(result)
        assert "COMPOSITE" in hints

    def test_single_tier_zero_coverage_uses_flat_hints_and_no_plan(self):
        candidate = ScoredJoinKeyCandidate(
            df1_columns=["id"],
            df2_columns=["event_id"],
            confidence=0.53,
            recommendation="ambiguous",
        )
        strategy = CascadedJoinStrategy(
            tiers=[
                CascadedJoinTier(
                    tier=1,
                    role="primary",
                    df1_columns=["id"],
                    df2_columns=["event_id"],
                    confidence=0.53,
                    recommendation="ambiguous",
                    relationship_type="unknown",
                    target_description="all rows; coverage reflects remaining rows with counterpart keys",
                    target_rows_df1=100,
                    target_rows_df2=100,
                    eligible_rows_df1=100,
                    eligible_rows_df2=100,
                    coverable_rows_df1=0,
                    coverable_rows_df2=0,
                    incremental_coverage_rate_df1=0.0,
                    incremental_coverage_rate_df2=0.0,
                    cumulative_coverage_rate_df1=0.0,
                    cumulative_coverage_rate_df2=0.0,
                ),
            ],
            predicted_coverage_rate_df1=0.0,
            predicted_coverage_rate_df2=0.0,
            predicted_orphan_rate_df1=1.0,
            predicted_orphan_rate_df2=1.0,
            warnings=["Significant uncovered rows remain after cascade assembly."],
        )
        result = JoinKeyScoringResult(candidates=[candidate], cascade_strategy=strategy)

        hints = format_hints(result)
        assert "Cascaded Strategy" not in hints
        assert "Candidate 1" in hints
        assert format_multijoin_plan(result) == ""
        assert format_plan(result) == {}

    def test_real_multitier_strategy_uses_cascade_hints_and_plan(self):
        strategy = CascadedJoinStrategy(
            tiers=[
                CascadedJoinTier(
                    tier=1,
                    role="primary",
                    df1_columns=["ref"],
                    df2_columns=["vch_no"],
                    confidence=0.8,
                    recommendation="strong",
                    relationship_type="unknown",
                    target_rows_df1=100,
                    target_rows_df2=100,
                    eligible_rows_df1=80,
                    eligible_rows_df2=80,
                    coverable_rows_df1=60,
                    coverable_rows_df2=60,
                    incremental_coverage_rate_df1=0.60,
                    incremental_coverage_rate_df2=0.60,
                    cumulative_coverage_rate_df1=0.60,
                    cumulative_coverage_rate_df2=0.60,
                ),
                CascadedJoinTier(
                    tier=2,
                    role="fallback",
                    df1_columns=["due_date", "amount"],
                    df2_columns=["date", "credit"],
                    confidence=0.6,
                    recommendation="moderate",
                    relationship_type="unknown",
                    source="synthesized_gap_fallback",
                    target_rows_df1=40,
                    target_rows_df2=40,
                    eligible_rows_df1=35,
                    eligible_rows_df2=35,
                    coverable_rows_df1=25,
                    coverable_rows_df2=25,
                    incremental_coverage_rate_df1=0.25,
                    incremental_coverage_rate_df2=0.25,
                    cumulative_coverage_rate_df1=0.85,
                    cumulative_coverage_rate_df2=0.85,
                ),
            ],
            predicted_coverage_rate_df1=0.85,
            predicted_coverage_rate_df2=0.85,
            predicted_orphan_rate_df1=0.15,
            predicted_orphan_rate_df2=0.15,
        )
        result = JoinKeyScoringResult(
            candidates=[
                ScoredJoinKeyCandidate(df1_columns=["ref"], df2_columns=["vch_no"], confidence=0.8),
                ScoredJoinKeyCandidate(
                    df1_columns=["due_date", "amount"],
                    df2_columns=["date", "credit"],
                    confidence=0.6,
                    is_composite=True,
                ),
            ],
            cascade_strategy=strategy,
        )

        hints = format_hints(result)
        plan = format_plan(result)
        assert "Cascaded Strategy" in hints
        assert "## Multi-Join Execution Plan" in format_multijoin_plan(result)
        assert plan["kind"] == "cascade"
        assert plan["tier_count"] == 2


class TestCascadeStrategy:
    def _make_candidate(
        self,
        df1_cols: list[str],
        df2_cols: list[str],
        confidence: float = 0.8,
        recommendation: str = "strong",
        relationship_type: str = "unknown",
        trial_metrics: TrialJoinMetrics | None = None,
        match_mode: str = "exact",
    ) -> ScoredJoinKeyCandidate:
        return ScoredJoinKeyCandidate(
            df1_columns=df1_cols,
            df2_columns=df2_cols,
            confidence=confidence,
            recommendation=recommendation,
            relationship_type=relationship_type,
            match_mode=match_mode,
            trial_join_metrics=trial_metrics,
        )

    def test_single_tier_when_primary_null_gap_is_low(self):
        n = 100
        df1 = pd.DataFrame(
            {
                "primary_id": [f"K{i:03d}" if i < 98 else None for i in range(n)],
                "fallback_key": [f"F{i:03d}" for i in range(n)],
            }
        )
        df2 = pd.DataFrame(
            {
                "txn_id": [f"K{i:03d}" if i < 98 else None for i in range(n)],
                "fallback_ref": [f"F{i:03d}" for i in range(n)],
            }
        )
        candidates = [
            self._make_candidate(["primary_id"], ["txn_id"], confidence=0.95),
            self._make_candidate(["fallback_key"], ["fallback_ref"], confidence=0.70),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 1
        assert strategy.tiers[0].tier == 1
        assert strategy.predicted_coverage_rate_df1 > 0.95
        assert strategy.predicted_coverage_rate_df2 > 0.95

    def test_tier2_selected_when_primary_gap_is_high(self):
        n = 100
        df1 = pd.DataFrame(
            {
                "primary_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "fallback_key": [f"F{i:03d}" for i in range(n)],
            }
        )
        df2 = pd.DataFrame(
            {
                "txn_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "fallback_ref": [f"F{i:03d}" for i in range(n)],
            }
        )
        candidates = [
            self._make_candidate(["primary_id"], ["txn_id"], confidence=0.92),
            self._make_candidate(["fallback_key"], ["fallback_ref"], confidence=0.62),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 2
        assert strategy.tiers[1].df1_columns == ["fallback_key"]
        assert strategy.tiers[1].df2_columns == ["fallback_ref"]
        assert strategy.tiers[1].incremental_coverage_rate_df1 >= 0.19
        assert strategy.tiers[1].incremental_coverage_rate_df2 >= 0.19

    def test_substring_primary_coverage_uses_coverable_rows(self):
        n = 100
        df1 = pd.DataFrame(
            {
                "ref": [f"TXN/VCH{i:03d}" for i in range(n)],
                "fallback_key": [f"F{i:03d}" for i in range(n)],
            }
        )
        df2 = pd.DataFrame(
            {
                "voucher_no": [f"VCH{i:03d}" if i < 60 else None for i in range(n)],
                "fallback_ref": [f"F{i:03d}" for i in range(n)],
            }
        )
        candidates = [
            self._make_candidate(
                ["ref"],
                ["voucher_no"],
                confidence=0.78,
                match_mode="substring",
            ),
            self._make_candidate(["fallback_key"], ["fallback_ref"], confidence=0.62),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 2
        assert strategy.tiers[0].match_mode == "substring"
        assert strategy.tiers[0].incremental_coverage_rate_df1 == pytest.approx(0.60)
        assert strategy.tiers[0].incremental_coverage_rate_df2 == pytest.approx(0.60)
        assert strategy.tiers[1].df1_columns == ["fallback_key"]
        assert strategy.tiers[1].df2_columns == ["fallback_ref"]
        assert strategy.tiers[1].incremental_coverage_rate_df1 == pytest.approx(0.40)
        assert strategy.tiers[1].incremental_coverage_rate_df2 == pytest.approx(0.40)

    def test_rows_eligible_but_unmatched_in_tier1_flow_to_tier2(self):
        df1 = pd.DataFrame(
            {
                "ref": [f"INV/VCH{i:03d}" for i in range(60)] + [f"PAY-{i:03d}" for i in range(30)],
                "due_date": [None] * 60 + [f"2025-04-{(i % 5) + 1:02d}" for i in range(30)],
                "debit": [None] * 60 + [float(1000 + i) for i in range(30)],
            }
        )
        df2 = pd.DataFrame(
            {
                "voucher_no": [f"VCH{i:03d}" for i in range(60)] + [None] * 30,
                "date": [None] * 60 + [f"2025-04-{(i % 5) + 1:02d}" for i in range(30)],
                "credit": [None] * 60 + [float(1000 + i) for i in range(30)],
            }
        )
        candidates = [
            self._make_candidate(["ref"], ["voucher_no"], confidence=0.78, match_mode="substring"),
            self._make_candidate(["due_date"], ["date"], confidence=0.44),
            self._make_candidate(["debit"], ["credit"], confidence=0.43),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 2
        assert strategy.tiers[0].incremental_coverage_rate_df1 == pytest.approx(60 / 90)
        assert strategy.tiers[0].incremental_coverage_rate_df2 == pytest.approx(60 / 90)
        assert strategy.tiers[1].source == "synthesized_gap_fallback"
        assert set(strategy.tiers[1].df1_columns) == {"due_date", "debit"}
        assert set(strategy.tiers[1].df2_columns) == {"date", "credit"}
        assert strategy.tiers[1].incremental_coverage_rate_df1 == pytest.approx(30 / 90)
        assert strategy.tiers[1].incremental_coverage_rate_df2 == pytest.approx(30 / 90)

    def test_asymmetric_remaining_pool_does_not_block_fallback(self):
        df1 = pd.DataFrame(
            {
                "ref": [f"INV/VCH{i:03d}" for i in range(95)] + [f"PAY-{i:03d}" for i in range(5)],
                "due_date": [None] * 95 + [f"01-Apr-25" for _ in range(5)],
                "debit": [None] * 95 + [float(2500 + i) for i in range(5)],
            }
        )
        df2 = pd.DataFrame(
            {
                "voucher_no": [f"VCH{i:03d}" for i in range(95)] + [None] * 35,
                "date": [None] * 95 + [f"2025-04-01" for _ in range(35)],
                "credit": [None] * 95 + [float(2500 + min(i, 4)) for i in range(35)],
            }
        )
        candidates = [
            self._make_candidate(["ref"], ["voucher_no"], confidence=0.80, match_mode="substring"),
            self._make_candidate(["due_date"], ["date"], confidence=0.44),
            self._make_candidate(["debit"], ["credit"], confidence=0.43),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 2
        assert strategy.tiers[1].source == "synthesized_gap_fallback"
        assert set(strategy.tiers[1].df1_columns) == {"due_date", "debit"}
        assert set(strategy.tiers[1].df2_columns) == {"date", "credit"}
        assert strategy.tiers[1].incremental_coverage_rate_df1 == pytest.approx(5 / 100)
        assert strategy.tiers[1].incremental_coverage_rate_df2 >= 0.20

    def test_correlated_null_fallback_is_skipped(self):
        n = 100
        df1 = pd.DataFrame(
            {
                "primary_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "corr_key": [f"C{i:03d}" if i < 83 else None for i in range(n)],
                "fallback_key": [f"F{i:03d}" for i in range(n)],
            }
        )
        df2 = pd.DataFrame(
            {
                "txn_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "corr_ref": [f"C{i:03d}" if i < 83 else None for i in range(n)],
                "fallback_ref": [f"F{i:03d}" for i in range(n)],
            }
        )
        candidates = [
            self._make_candidate(["primary_id"], ["txn_id"], confidence=0.90),
            self._make_candidate(["corr_key"], ["corr_ref"], confidence=0.88),
            self._make_candidate(["fallback_key"], ["fallback_ref"], confidence=0.60),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 2
        assert strategy.tiers[1].df1_columns == ["fallback_key"]
        assert strategy.tiers[1].df2_columns == ["fallback_ref"]

    def test_stops_when_incremental_coverage_below_minimum(self):
        n = 100
        df1 = pd.DataFrame(
            {
                "primary_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "weak_fallback": [f"W{i:03d}" if i < 82 else None for i in range(n)],
            }
        )
        df2 = pd.DataFrame(
            {
                "txn_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "weak_ref": [f"W{i:03d}" if i < 82 else None for i in range(n)],
            }
        )
        candidates = [
            self._make_candidate(["primary_id"], ["txn_id"], confidence=0.90),
            self._make_candidate(["weak_fallback"], ["weak_ref"], confidence=0.90),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 1
        assert strategy.warnings
        assert "No valid fallback candidate" in strategy.warnings[0]

    def test_explosion_warning_propagates_to_tier(self):
        n = 100
        df1 = pd.DataFrame(
            {
                "primary_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "fallback_key": [f"F{i:03d}" for i in range(n)],
            }
        )
        df2 = pd.DataFrame(
            {
                "txn_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "fallback_ref": [f"F{i:03d}" for i in range(n)],
            }
        )
        explosion_metrics = TrialJoinMetrics(
            match_rate=0.8,
            explosion_ratio=2.6,
            unmatched_pct=0.2,
            one_to_one_ratio=0.1,
            trial_score=0.45,
        )
        candidates = [
            self._make_candidate(["primary_id"], ["txn_id"], confidence=0.90),
            self._make_candidate(
                ["fallback_key"],
                ["fallback_ref"],
                confidence=0.65,
                relationship_type="N:M",
                trial_metrics=explosion_metrics,
            ),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 2
        assert any("explosion ratio" in warning for warning in strategy.tiers[1].warnings)

    def test_low_null_gap_skips_fallback_search_even_with_unmatched_rows(self, monkeypatch):
        called = False

        def fake_synthesize(*args, **kwargs):
            nonlocal called
            called = True
            return []

        monkeypatch.setattr(cascade_module, "_synthesize_gap_fallback_candidates", fake_synthesize)

        df1 = pd.DataFrame(
            {
                "primary_id": [f"K{i:03d}" for i in range(100)],
                "fallback_key": [f"F{i:03d}" for i in range(100)],
            }
        )
        df2 = pd.DataFrame(
            {
                "txn_id": [f"K{i:03d}" for i in range(80)] + [f"X{i:03d}" for i in range(20)],
                "fallback_ref": [f"F{i:03d}" for i in range(100)],
            }
        )
        candidates = [
            self._make_candidate(["primary_id"], ["txn_id"], confidence=0.90),
            self._make_candidate(["fallback_key"], ["fallback_ref"], confidence=0.62),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 1
        assert not called

    def test_synthesizes_temporal_measure_fallback_for_gap_subset(self):
        n = 120
        gap_dates = [f"2025-01-{(i % 5) + 1:02d}" for i in range(30)]
        gap_amounts = [float((i % 6) * 10 + (i // 6) * 100) for i in range(30)]
        df1 = pd.DataFrame(
            {
                "primary_id": [f"K{i:03d}" if i < 90 else None for i in range(n)],
                "txn_date": [f"2025-02-{(i % 4) + 1:02d}" if i < 90 else gap_dates[i - 90] for i in range(n)],
                "amount": [float(i % 7) if i < 90 else gap_amounts[i - 90] for i in range(n)],
            }
        )
        df2 = pd.DataFrame(
            {
                "txn_id": [f"K{i:03d}" if i < 90 else None for i in range(n)],
                "posting_date": [f"2025-02-{(i % 4) + 1:02d}" if i < 90 else gap_dates[i - 90] for i in range(n)],
                "net_amount": [float(i % 7) if i < 90 else gap_amounts[i - 90] for i in range(n)],
            }
        )
        candidates = [
            self._make_candidate(["primary_id"], ["txn_id"], confidence=0.93),
            self._make_candidate(
                ["txn_date"],
                ["posting_date"],
                confidence=0.42,
                relationship_type="N:M",
                trial_metrics=TrialJoinMetrics(
                    match_rate=1.0,
                    explosion_ratio=6.0,
                    unmatched_pct=0.0,
                    one_to_one_ratio=0.05,
                    trial_score=0.10,
                ),
            ),
            self._make_candidate(
                ["amount"],
                ["net_amount"],
                confidence=0.41,
                relationship_type="N:M",
                trial_metrics=TrialJoinMetrics(
                    match_rate=1.0,
                    explosion_ratio=5.5,
                    unmatched_pct=0.0,
                    one_to_one_ratio=0.05,
                    trial_score=0.12,
                ),
            ),
        ]

        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        assert len(strategy.tiers) == 2
        assert strategy.tiers[1].source == "synthesized_gap_fallback"
        assert strategy.tiers[1].df1_columns == ["txn_date", "amount"]
        assert strategy.tiers[1].df2_columns == ["posting_date", "net_amount"]

    def test_cascaded_prompt_formatting_contains_tiers_and_overrides(self):
        n = 100
        df1 = pd.DataFrame(
            {
                "primary_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "fallback_key": [f"F{i:03d}" for i in range(n)],
                "extra_key": [f"E{i:03d}" for i in range(n)],
            }
        )
        df2 = pd.DataFrame(
            {
                "txn_id": [f"K{i:03d}" if i < 80 else None for i in range(n)],
                "fallback_ref": [f"F{i:03d}" for i in range(n)],
                "extra_ref": [f"E{i:03d}" for i in range(n)],
            }
        )
        candidates = [
            self._make_candidate(["primary_id"], ["txn_id"], confidence=0.90),
            self._make_candidate(["fallback_key"], ["fallback_ref"], confidence=0.63),
            self._make_candidate(["extra_key"], ["extra_ref"], confidence=0.52),
        ]
        strategy = build_cascade_strategy(df1, df2, candidates)
        assert strategy is not None
        result = JoinKeyScoringResult(candidates=candidates, cascade_strategy=strategy)

        hints = fmt_hints(result)
        assert "Cascaded Strategy" in hints
        assert "Tier 1" in hints
        assert "Tier 2" in hints
        assert "Additional candidates" in hints
        assert "Estimated orphan rates" in hints


# --- Semantic Type Classification Tests ---

class TestSemanticTypeClassification:
    def test_identifier_inferred_from_high_uniqueness_codes(self):
        s = pd.Series([f"ORD-{i:05d}" for i in range(300)])
        profile = profile_column(s, "col")
        assert profile.semantic_type == "identifier"
        assert profile.semantic_confidence >= 0.7

    def test_measure_inferred_from_numeric_continuous_values(self):
        s = pd.Series([float(i) * 1.37 for i in range(300)])
        profile = profile_column(s, "col")
        assert profile.semantic_type == "measure"
        assert profile.semantic_confidence >= 0.6

    def test_temporal_inferred_from_parseable_date_strings(self):
        s = pd.Series([f"2025-01-{(i % 28) + 1:02d}" for i in range(300)])
        profile = profile_column(s, "col")
        assert profile.semantic_type == "temporal"
        assert profile.datetime_parse_rate > 0.9

    def test_dimension_inferred_from_low_cardinality_values(self):
        s = pd.Series(["paid", "failed", "pending", "paid"] * 75)
        profile = profile_column(s, "col")
        assert profile.semantic_type == "dimension"
        assert profile.semantic_confidence >= 0.6

    def test_numeric_integer_high_uniqueness_can_be_identifier(self):
        s = pd.Series([100000 + i for i in range(300)])
        profile = profile_column(s, "col")
        assert profile.semantic_type in {"identifier", "measure"}
        assert profile.semantic_confidence >= 0.5

    def test_erp_reference_like_strings_moderate_uniqueness(self):
        """Duplicate-heavy reference fields with mixed formats (no single regex)."""
        n = 150
        # ~45 distinct heterogeneous tokens; repeats reduce uniqueness to ~0.3–0.4
        base = (
            ["OUTGOING PAYMENT", "ADVANCE", "Op. Bal"]
            + [f"DS/CIW-24/{i:02d}" for i in range(15)]
            + [f"BEN-U-{3002848000 + i}" for i in range(12)]
            + [f"PDC-{234000 + i}" for i in range(10)]
            + ["NEW-E-3003329837", "PUN-S-3004083239", "DS/CIW-24/99"]
        )
        rng = __import__("random").Random(0)
        vals = [rng.choice(base) for _ in range(n)]
        s = pd.Series(vals)
        profile = profile_column(s, "Reference")
        assert profile.semantic_type == "identifier"
        assert profile.semantic_confidence >= 0.45


# --- Semantic Role Penalty Tests ---

class TestSemanticRolePenalty:
    def _make_profile(self, semantic_type: str, confidence: float = 1.0) -> ColumnProfile:
        return ColumnProfile(
            name="x",
            dtype_category="string",
            semantic_type=semantic_type,
            semantic_confidence=confidence,
        )

    def test_identifier_identifier_boost(self):
        a = self._make_profile("identifier")
        b = self._make_profile("identifier")
        assert semantic_role_penalty(a, b) == 1.0

    def test_measure_measure_penalty(self):
        a = self._make_profile("measure")
        b = self._make_profile("measure")
        assert semantic_role_penalty(a, b) == 0.20

    def test_identifier_measure_strong_penalty(self):
        a = self._make_profile("identifier")
        b = self._make_profile("measure")
        assert semantic_role_penalty(a, b) == 0.08

    def test_temporal_penalty(self):
        a = self._make_profile("temporal")
        b = self._make_profile("identifier")
        assert semantic_role_penalty(a, b) == 0.45

    def test_dimension_dimension_penalty(self):
        a = self._make_profile("dimension")
        b = self._make_profile("dimension")
        assert semantic_role_penalty(a, b) == 0.25

    def test_unknown_unknown_neutral(self):
        a = self._make_profile("unknown")
        b = self._make_profile("unknown")
        assert semantic_role_penalty(a, b) == 0.6

    def test_low_confidence_blends_toward_neutral(self):
        a = self._make_profile("identifier", confidence=0.1)
        b = self._make_profile("measure", confidence=0.1)
        score = semantic_role_penalty(a, b)
        assert 0.5 <= score <= 0.65


# --- Amount Column Ranking Integration Tests ---

class TestAmountColumnRanking:
    def test_identifier_ranks_above_amount(self):
        """When both identifier and amount columns exist, identifier should rank higher."""
        df1 = pd.DataFrame({
            "order_id": [f"ORD-{i:04d}" for i in range(200)],
            "amount": [float(i * 10.5) for i in range(200)],
            "tax_amount": [float(i * 1.05) for i in range(200)],
        })
        df2 = pd.DataFrame({
            "OrderID": [f"ORD-{i:04d}" for i in range(200)],
            "amount": [float(i * 10.5 + 0.01) for i in range(200)],
            "gst_amount": [float(i * 1.05 + 0.01) for i in range(200)],
        })
        result = score_join_keys(df1, df2)
        top = result.candidates[0]
        assert "order_id" in top.df1_columns
        assert "OrderID" in top.df2_columns

        # Amount columns should not be in top 3
        for cand in result.candidates[:3]:
            col1 = cand.df1_columns[0] if len(cand.df1_columns) == 1 else ""
            col2 = cand.df2_columns[0] if len(cand.df2_columns) == 1 else ""
            assert not (col1 == "amount" and col2 == "amount"), (
                "amount ↔ amount should not be in top 3 when order_id exists"
            )

    def test_numeric_identifier_not_dampened_as_measure(self):
        """Numeric identifiers should not be treated as measure-like in late ranking."""
        ids = [100000 + i for i in range(200)]
        amounts = [float((i % 7) * 10) for i in range(200)]
        df1 = pd.DataFrame({
            "Transaction ID": ids,
            "amount": amounts,
        })
        df2 = pd.DataFrame({
            "Transaction ID": ids,
            "Amount": amounts,
        })

        result = score_join_keys(df1, df2)
        top = result.candidates[0]
        assert top.df1_columns == ["Transaction ID"]
        assert top.df2_columns == ["Transaction ID"]
        assert top.confidence > 0.70


# --- Real Dataset Pair Tests ---

ROOT_DIR = Path(__file__).resolve().parents[2]
def _read_dataset_file(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path, low_memory=False)
    return pd.read_excel(path)


class TestTemporalOnlySingleColumnPenalty:
    """Pure date↔date single-column pairs should not appear in the top five hints (test13–15)."""

    @pytest.mark.parametrize(
        "subdir, left_name, right_name",
        [
            ("test14", "Homelane Ledger.csv", "Decore space.csv"),
            ("test15", "Ergomaxx_India_Pvt_Ltd_Ledger.csv", "Homelane_ledger.csv"),
            ("test13", "AATHARV Ledger - Vendor Ledger.csv", "AATHARV Ledger.xlsx"),
        ],
    )
    def test_temporal_only_single_column_not_in_top_five_real_ledgers(
        self, subdir: str, left_name: str, right_name: str
    ):
        left_path = ROOT_DIR / subdir / left_name
        right_path = ROOT_DIR / subdir / right_name
        if not left_path.is_file() or not right_path.is_file():
            pytest.skip("Dataset files not available")

        if right_name.endswith(".xlsx"):
            pytest.importorskip("openpyxl")

        df_left = _read_dataset_file(left_path)
        df_right = _read_dataset_file(right_path)
        result = score_join_keys(df_left, df_right)
        top5 = result.candidates[:5]

        for c in top5:
            assert not is_temporal_only_single_column_candidate(c, result.column_profiles), (
                f"Unexpected temporal-only top-5 key: {c.df1_columns} {c.df2_columns} "
                f"conf={c.confidence:.3f}"
            )


def _read_test10_gse(path: Path) -> pd.DataFrame:
    """GSE ledger: legacy files use dd/mm/yyyy in column 1; prod exports omit that filter."""
    df = pd.read_csv(path, low_memory=False, encoding="utf-8-sig")
    first_col = df.columns[0]
    mask = df[first_col].astype(str).str.strip().str.match(r"^\d{2}/\d{2}/\d{4}$", na=False)
    if mask.any():
        return df.loc[mask].copy()
    return df.copy()


def _read_test10_trinity(path: Path) -> pd.DataFrame:
    """Trinity ledger: skip preamble to `Date,Particulars` header (any case); filter to dated rows."""
    lines = path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    header_idx = None
    for i, line in enumerate(lines):
        low = line.lower()
        if low.startswith("date,") and "particulars" in low:
            header_idx = i
            break
    if header_idx is None:
        raise ValueError(f"Could not find header row in {path}")

    df = pd.read_csv(path, skiprows=header_idx, low_memory=False, encoding="utf-8-sig")
    date_col = df.columns[0]
    mask = df[date_col].astype(str).str.strip().str.match(r"^\d{2}-[A-Za-z]{3}-\d{2}$", na=False)
    if mask.any():
        return df.loc[mask].copy()
    return df.copy()


@lru_cache(maxsize=None)
def _score_dataset_pair(
    test_folder: str,
    file1_name: str,
    file2_name: str,
) -> JoinKeyScoringResult:
    file1_path = ROOT_DIR / test_folder / file1_name
    file2_path = ROOT_DIR / test_folder / file2_name
    if not file1_path.exists() or not file2_path.exists():
        pytest.skip(
            f"Real dataset files not available: {file1_path.name}, {file2_path.name}"
        )
    df1 = _read_dataset_file(file1_path)
    df2 = _read_dataset_file(file2_path)
    return score_join_keys(df1, df2)


def _candidate_matches_expected(
    candidate,
    expected_df1_columns: list[str],
    expected_df2_columns: list[str],
) -> bool:
    if len(candidate.df1_columns) != len(expected_df1_columns):
        return False
    if len(candidate.df2_columns) != len(expected_df2_columns):
        return False

    # For composite keys, allow either column order as long as pairings match.
    expected_pairs = set(zip(expected_df1_columns, expected_df2_columns))
    candidate_pairs = set(zip(candidate.df1_columns, candidate.df2_columns))
    return candidate_pairs == expected_pairs


def _find_candidate_rank_and_confidence(
    result: JoinKeyScoringResult,
    expected_df1_columns: list[str],
    expected_df2_columns: list[str],
) -> tuple[int, float, bool]:
    for rank, candidate in enumerate(result.candidates, start=1):
        if _candidate_matches_expected(
            candidate, expected_df1_columns, expected_df2_columns
        ):
            return rank, candidate.confidence, candidate.is_composite
    return -1, 0.0, False


class TestRealDatasetPairs:
    @pytest.mark.parametrize(
        (
            "test_folder,file1_name,file2_name,expected_df1_columns,"
            "expected_df2_columns,max_rank,min_confidence,expect_composite"
        ),
        [
            pytest.param(
                "test1",
                "cashfree_payin.csv",
                "oms_sample.csv",
                ["Merchant Reference Id"],
                ["reference_id"],
                10,
                0.40,
                False,
                id="test1_cashfree_vs_oms_reference_id",
            ),
            pytest.param(
                "test2",
                "file1.csv",
                "file2.csv",
                ["third_party_booking_id"],
                ["voucher"],
                10,
                0.45,
                False,
                id="test2_booking_id_vs_voucher",
            ),
            pytest.param(
                "test3",
                "Flipkart oms file for test(May 2025).csv",
                "unicommerce sales data may.csv",
                ["Order ID"],
                ["Sale Order Number"],
                200,
                0.50,
                False,
                id="test3_order_id_vs_sale_order_number",
            ),
            pytest.param(
                "test4",
                "Folkhomes - Walmart - Marketplace Report - Jul'25.csv",
                "Folkhomes - Walmart - Order Report - Jul'25.csv",
                ["Partner GTIN", "Partner Item Id"],
                ["GTIN", "VENDOR_SKU"],
                3,
                0.65,
                True,
                id="test4_gtin_vendor_sku_composite",
            ),
            pytest.param(
                "test5",
                "Tatacliq oms.xlsx",
                "Tatacliq settlement.xlsx",
                ["Transaction ID"],
                ["Transaction ID"],
                20,
                0.45,
                False,
                id="test5_transaction_id_match",
            ),
            pytest.param(
                "test6",
                "ERP Raw.csv",
                "POS File.csv",
                ["NET_AMOUNT"],
                ["Amount"],
                10,
                0.49,
                False,
                id="test6_net_amount_vs_amount",
            ),
        ],
    )
    def test_expected_key_pair_is_ranked(
        self,
        test_folder: str,
        file1_name: str,
        file2_name: str,
        expected_df1_columns: list[str],
        expected_df2_columns: list[str],
        max_rank: int,
        min_confidence: float,
        expect_composite: bool,
    ):
        result = _score_dataset_pair(test_folder, file1_name, file2_name)

        rank, confidence, is_composite = _find_candidate_rank_and_confidence(
            result, expected_df1_columns, expected_df2_columns
        )
        assert rank != -1, (
            f"Expected candidate {expected_df1_columns} <-> "
            f"{expected_df2_columns} was not found"
        )
        assert rank <= max_rank, (
            f"Expected candidate {expected_df1_columns} <-> {expected_df2_columns} "
            f"ranked too low: got rank {rank}, expected <= {max_rank}"
        )
        assert confidence >= min_confidence, (
            f"Expected candidate {expected_df1_columns} <-> {expected_df2_columns} "
            f"confidence too low: got {confidence:.3f}, expected >= {min_confidence:.3f}"
        )
        assert is_composite == expect_composite

    def test_test10_prefers_embedded_voucher_key_over_amount_pair(self):
        file1_path = ROOT_DIR / "test10" / "GSE _ledger 25-26.csv"
        file2_path = ROOT_DIR / "test10" / "TRINITY LEDGER 25-26.csv"
        if not file1_path.exists() or not file2_path.exists():
            pytest.skip("Real dataset files not available for test10")

        df1 = _read_test10_gse(file1_path)
        df2 = _read_test10_trinity(file2_path)
        result = score_join_keys(df1, df2)

        top = result.candidates[0]
        assert top.df1_columns == ["ref"]
        assert top.df2_columns == ["vch_no"]

        assert result.cascade_strategy is not None
        assert len(result.cascade_strategy.tiers) >= 2
        tier1 = result.cascade_strategy.tiers[0]
        tier2 = result.cascade_strategy.tiers[1]
        assert tier1.df1_columns == ["ref"]
        assert tier1.df2_columns == ["vch_no"]
        assert tier1.match_mode == "substring"
        assert tier1.incremental_coverage_rate_df2 > 0.30
        assert tier2.source == "synthesized_gap_fallback"
        assert tier2.incremental_coverage_rate_df2 > 0.20
        assert result.cascade_strategy.predicted_coverage_rate_df2 > tier1.incremental_coverage_rate_df2


# --- Pre-filter Tests ---

class TestPrefilter:
    def _make_profile(
        self,
        name: str,
        canonical_values: set | None = None,
        detected_pattern: str | None = None,
        semantic_type: str = "unknown",
    ) -> ColumnProfile:
        return ColumnProfile(
            name=name,
            dtype_category="string",
            canonical_values=canonical_values or set(),
            detected_pattern=detected_pattern,
            semantic_type=semantic_type,
        )

    def test_value_overlap_pairs_found(self):
        """Pairs with shared canonical values are generated."""
        profiles_1 = {"col_a": self._make_profile("col_a", canonical_values={"x", "y"})}
        profiles_2 = {"col_b": self._make_profile("col_b", canonical_values={"y", "z"})}
        pairs = _value_overlap_pairs(profiles_1, profiles_2)
        assert ("col_a", "col_b") in pairs

    def test_value_overlap_no_shared_values(self):
        """No pairs when canonical values don't overlap."""
        profiles_1 = {"col_a": self._make_profile("col_a", canonical_values={"x"})}
        profiles_2 = {"col_b": self._make_profile("col_b", canonical_values={"z"})}
        pairs = _value_overlap_pairs(profiles_1, profiles_2)
        assert len(pairs) == 0

    def test_name_token_pairs_found(self):
        """Pairs with shared column name tokens are generated."""
        profiles_1 = {"order_id": self._make_profile("order_id")}
        profiles_2 = {"Order_Number": self._make_profile("Order_Number")}
        pairs = _name_token_pairs(profiles_1, profiles_2)
        assert ("order_id", "Order_Number") in pairs  # shared token "order"

    def test_name_token_camel_case_split(self):
        """CamelCase names are tokenized and matched."""
        profiles_1 = {"MerchantRefId": self._make_profile("MerchantRefId")}
        profiles_2 = {"reference_id": self._make_profile("reference_id")}
        pairs = _name_token_pairs(profiles_1, profiles_2)
        # "MerchantRefId" -> {"merchant", "ref", "id"}, "reference_id" -> {"reference", "id"}
        assert ("MerchantRefId", "reference_id") in pairs  # shared token "id"

    def test_pattern_pairs_found(self):
        """Pairs with matching detected patterns are generated."""
        profiles_1 = {"col_a": self._make_profile("col_a", detected_pattern="numeric_id")}
        profiles_2 = {"col_b": self._make_profile("col_b", detected_pattern="numeric_id")}
        pairs = _pattern_pairs(profiles_1, profiles_2)
        assert ("col_a", "col_b") in pairs

    def test_pattern_pairs_different_patterns(self):
        """Different patterns don't generate pairs."""
        profiles_1 = {"col_a": self._make_profile("col_a", detected_pattern="uuid")}
        profiles_2 = {"col_b": self._make_profile("col_b", detected_pattern="email")}
        pairs = _pattern_pairs(profiles_1, profiles_2)
        assert len(pairs) == 0

    def test_pattern_pairs_none_pattern_excluded(self):
        """None patterns don't generate pairs."""
        profiles_1 = {"col_a": self._make_profile("col_a", detected_pattern=None)}
        profiles_2 = {"col_b": self._make_profile("col_b", detected_pattern=None)}
        pairs = _pattern_pairs(profiles_1, profiles_2)
        assert len(pairs) == 0

    def test_identifier_pairs_found(self):
        """Both-identifier pairs are generated."""
        profiles_1 = {"id_a": self._make_profile("id_a", semantic_type="identifier")}
        profiles_2 = {"id_b": self._make_profile("id_b", semantic_type="identifier")}
        pairs = _identifier_pairs(profiles_1, profiles_2)
        assert ("id_a", "id_b") in pairs

    def test_identifier_pairs_non_identifier_excluded(self):
        """Non-identifier columns are excluded."""
        profiles_1 = {"id_a": self._make_profile("id_a", semantic_type="identifier")}
        profiles_2 = {"amt": self._make_profile("amt", semantic_type="measure")}
        pairs = _identifier_pairs(profiles_1, profiles_2)
        assert len(pairs) == 0

    def test_union_covers_all_strategies(self):
        """Union of strategies includes all individual results."""
        profiles_1 = {
            "col_val": self._make_profile("col_val", canonical_values={"shared"}),
            "order_id": self._make_profile("order_id"),
            "col_pat": self._make_profile("col_pat", detected_pattern="uuid"),
            "id_col": self._make_profile("id_col", semantic_type="identifier"),
        }
        profiles_2 = {
            "col_b": self._make_profile("col_b", canonical_values={"shared"}),
            "order_num": self._make_profile("order_num"),
            "col_c": self._make_profile("col_c", detected_pattern="uuid"),
            "id_other": self._make_profile("id_other", semantic_type="identifier"),
        }
        union = generate_candidate_pairs(profiles_1, profiles_2)
        assert ("col_val", "col_b") in union      # value overlap
        assert ("order_id", "order_num") in union  # name token "order"
        assert ("col_pat", "col_c") in union       # same pattern
        assert ("id_col", "id_other") in union     # both identifiers

    def test_prefilter_skipped_for_small_datasets(self):
        """M*N <= 500 bypasses pre-filtering entirely."""
        df1 = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
        df2 = pd.DataFrame({"c": [1, 2], "d": [5, 6]})
        result = score_join_keys(df1, df2)
        # 2*2 = 4 pairs, below threshold
        assert result.prefilter_candidate_pairs == 0
        assert result.pairs_evaluated == 4
        assert result.total_possible_pairs == 4

    def test_prefilter_retains_all_test_targets(self):
        """All 6 real dataset target pairs survive pre-filtering."""
        test_cases = [
            ("test1", "cashfree_payin.csv", "oms_sample.csv",
             "Merchant Reference Id", "reference_id"),
            ("test2", "file1.csv", "file2.csv",
             "third_party_booking_id", "voucher"),
            ("test3", "Flipkart oms file for test(May 2025).csv",
             "unicommerce sales data may.csv", "Order ID", "Sale Order Number"),
            ("test5", "Tatacliq oms.xlsx", "Tatacliq settlement.xlsx",
             "Transaction ID", "Transaction ID"),
            ("test6", "ERP Raw.csv", "POS File.csv",
             "NET_AMOUNT", "Amount"),
        ]
        for test_folder, file1, file2, col1, col2 in test_cases:
            file1_path = ROOT_DIR / test_folder / file1
            file2_path = ROOT_DIR / test_folder / file2
            if not file1_path.exists() or not file2_path.exists():
                pytest.skip(f"Test data not found: {test_folder}")
            df1 = _read_dataset_file(file1_path)
            df2 = _read_dataset_file(file2_path)
            profiles_1 = profile_dataframe(df1)
            profiles_2 = profile_dataframe(df2)
            m, n = len(profiles_1), len(profiles_2)
            if m * n <= PREFILTER_MIN_PAIRS:
                continue  # pre-filter wouldn't be used
            candidates = generate_candidate_pairs(profiles_1, profiles_2)
            assert (col1, col2) in candidates, (
                f"{test_folder}: ({col1}, {col2}) not in candidate pairs"
            )


# --- Vectorization Equivalence Tests ---

class TestVectorizedEquivalence:
    """Verify vectorized paths produce identical results to scalar paths."""

    @pytest.mark.parametrize("value", [
        "HELLO", "  hello  ", "hello-world", "hello_world", "007", "0100",
        "$1,234.56", "2024-01-15", "1.0", "1.25", "", "abc123",
        "01/15/2024", "2024/06/01", "$99.99", "ORD-001", "00042",
        "+3.14", "-0", "0", "100", "HELLO_WORLD-123",
    ])
    def test_canonicalize_series_matches_scalar(self, value):
        """Each value must produce the same result via scalar and vectorized paths."""
        scalar_result = canonicalize(value)
        series_result = canonicalize_series(pd.Series([value])).iloc[0]
        assert scalar_result == series_result, (
            f"Mismatch for {value!r}: scalar={scalar_result!r}, series={series_result!r}"
        )

    def test_canonicalize_series_batch(self):
        """Batch of mixed values all match scalar canonicalize."""
        values = [
            "ABC", "  spaced  ", "$100.00", "2024-03-15", "007",
            "hello-world", "1.50", "ORDER_123", "01/02/2025",
        ]
        series = pd.Series(values)
        vectorized = canonicalize_series(series).tolist()
        scalar = [canonicalize(v) for v in values]
        assert vectorized == scalar

    def test_canonicalize_series_skips_textual_date_parsing_for_non_date_values(self, monkeypatch):
        calls = 0
        original = pd.to_datetime

        def wrapped(*args, **kwargs):
            nonlocal calls
            calls += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(pd, "to_datetime", wrapped)

        values = pd.Series(["TXN-001", "ORDER-002", "BANK-REF-003"])
        result = canonicalize_series(values).tolist()

        assert result == [canonicalize(v) for v in values]
        assert calls == 0

    def test_canonicalize_series_uses_textual_date_parsing_when_needed(self, monkeypatch):
        calls = 0
        original = pd.to_datetime

        def wrapped(*args, **kwargs):
            nonlocal calls
            calls += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(pd, "to_datetime", wrapped)

        values = pd.Series(["01-Apr-25", "02-Apr-25"])
        result = canonicalize_series(values).tolist()

        assert result == [canonicalize(v) for v in values]
        assert calls > 0

    def test_build_canonical_key_series_uses_cache(self, monkeypatch):
        calls = 0
        original = trial_join_module.canonicalize_series

        def wrapped(*args, **kwargs):
            nonlocal calls
            calls += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(trial_join_module, "canonicalize_series", wrapped)

        df = pd.DataFrame({"id": ["ORD-001", "ORD-002", None]})
        profiles = profile_dataframe(df)
        cache = {}

        first = trial_join_module.build_canonical_key_series(
            df,
            ["id"],
            profiles=profiles,
            cache=cache,
            side="df1",
        )
        second = trial_join_module.build_canonical_key_series(
            df,
            ["id"],
            profiles=profiles,
            cache=cache,
            side="df1",
        )

        assert first.equals(second)
        assert calls == 1

    def test_build_tuple_set_vectorized(self):
        """Vectorized _build_tuple_set matches manual iterrows approach."""
        from app.utils.join_key_scorer.composite import _build_tuple_set

        df = pd.DataFrame({
            "a": ["ORD-001", "ORD-002", "ORD-003", None],
            "b": ["X1", "X2", None, "X4"],
        })

        vectorized_result = _build_tuple_set(df, ["a", "b"])

        # Manual scalar approach (old implementation)
        manual_result = set()
        for _, row in df[["a", "b"]].dropna().iterrows():
            key = tuple(canonicalize(str(v)) for v in row)
            manual_result.add(key)

        assert vectorized_result == manual_result


# --- Substring Containment Tests ---

class TestSubstringContainment:
    """Tests for the substring containment signal and its integration."""

    def _make_profile(
        self,
        name: str,
        values: list,
        dtype_category: str = "string",
        semantic_type: str = "identifier",
        semantic_confidence: float = 0.8,
        **overrides,
    ) -> ColumnProfile:
        """Helper to build a ColumnProfile with raw_unique_values populated."""
        raw_unique_values = {v for v in values if v is not None}
        non_null_count = len([v for v in values if v is not None])
        default_unique_count = len(raw_unique_values)
        default_uniqueness = default_unique_count / non_null_count if non_null_count else 0.0
        return ColumnProfile(
            name=name,
            dtype_category=dtype_category,
            total_count=len(values),
            unique_count=default_unique_count,
            uniqueness_ratio=default_uniqueness,
            raw_unique_values=raw_unique_values,
            canonical_values={canonicalize(str(v)) for v in raw_unique_values} if dtype_category == "string" else set(),
            semantic_type=semantic_type,
            semantic_confidence=semantic_confidence,
            **overrides,
        )

    def test_substring_signal_basic(self):
        """Short identifiers embedded in long reference strings should score > 0.5."""
        long_refs = [
            "BNK1/2025/04/000584-VB/29/02-25-26/TP/00117-Payment",
            "BNK1/2025/04/000585-VB/30/03-25-26/TP/00118-Payment",
            "BNK1/2025/04/000586-VB/31/04-25-26/TP/00119-Payment",
            "BNK1/2025/04/000587-VB/01/05-25-26/TP/00120-Payment",
        ]
        short_ids = ["25-26/TP/00117", "25-26/TP/00118", "25-26/TP/00119", "25-26/TP/00120"]

        prof_long = self._make_profile("ref", long_refs)
        prof_short = self._make_profile("vch_no", short_ids)

        score = substring_containment(prof_long, prof_short)
        assert score > 0.5, f"Expected > 0.5, got {score}"

    def test_substring_no_relationship(self):
        """Columns with similar-length, unrelated values should score 0.0."""
        vals_a = ["ALPHA-001", "BETA-002", "GAMMA-003", "DELTA-004"]
        vals_b = ["XRAY-999", "YANK-888", "ZULU-777", "WISK-666"]

        prof_a = self._make_profile("col_a", vals_a)
        prof_b = self._make_profile("col_b", vals_b)

        score = substring_containment(prof_a, prof_b)
        assert score == 0.0, f"Expected 0.0, got {score}"

    def test_substring_numeric_columns(self):
        """Numeric columns should return 0.0 (early exit)."""
        prof_a = self._make_profile("amount", ["100.00", "200.00"], dtype_category="numeric")
        prof_b = self._make_profile("total", ["100.00", "300.00"], dtype_category="numeric")

        score = substring_containment(prof_a, prof_b)
        assert score == 0.0

    def test_substring_short_values_filtered(self):
        """Values shorter than 4 chars should be filtered out, resulting in 0.0."""
        long_vals = ["ABCDEFGHIJKLMNOP", "QRSTUVWXYZ123456"]
        short_vals = ["a", "bc", "de"]  # all < 4 chars

        prof_long = self._make_profile("long_col", long_vals)
        prof_short = self._make_profile("short_col", short_vals)

        score = substring_containment(prof_long, prof_short)
        assert score == 0.0

    def test_coverable_masks_dedupes_substring_inputs(self, monkeypatch):
        observed = {}

        def fake_match(left_values, right_values):
            observed["left_values"] = left_values
            observed["right_values"] = right_values
            return {"abc123", "def456"}, {"txn-abc123", "txn-def456"}, 1.0, 1.0

        monkeypatch.setattr(cascade_module, "substring_match_value_sets", fake_match)

        candidate = ScoredJoinKeyCandidate(
            df1_columns=["left_id"],
            df2_columns=["right_id"],
            match_mode="substring",
        )
        key_series_df1 = pd.Series(["abc123", "abc123", "def456", None])
        key_series_df2 = pd.Series(["txn-abc123", "txn-abc123", "txn-def456", None])
        eligible_gap_mask_df1 = pd.Series([True, True, True, False])
        eligible_gap_mask_df2 = pd.Series([True, True, True, False])

        mask_df1, mask_df2 = cascade_module._coverable_masks_for_candidate(
            candidate=candidate,
            key_series_df1=key_series_df1,
            key_series_df2=key_series_df2,
            eligible_gap_mask_df1=eligible_gap_mask_df1,
            eligible_gap_mask_df2=eligible_gap_mask_df2,
        )

        assert sorted(observed["left_values"]) == ["abc123", "def456"]
        assert sorted(observed["right_values"]) == ["txn-abc123", "txn-def456"]
        assert mask_df1.tolist() == [True, True, True, False]
        assert mask_df2.tolist() == [True, True, True, False]

    def test_prefilter_substring_pairs(self):
        """_substring_pairs() should generate the pair when substring relationship exists."""
        long_refs = [
            "BNK1/2025/04/000584-VB/29/02-25-26/TP/00117-Payment",
            "BNK1/2025/04/000585-VB/30/03-25-26/TP/00118-Payment",
        ]
        short_ids = ["25-26/TP/00117", "25-26/TP/00118"]

        profiles_1 = {"ref": self._make_profile("ref", long_refs)}
        profiles_2 = {"vch_no": self._make_profile("vch_no", short_ids)}

        pairs = _substring_pairs(profiles_1, profiles_2)
        assert ("ref", "vch_no") in pairs

    def test_substring_candidate_columns_prune_temporal_contact_and_index_fields(self):
        profiles = {
            "ref": self._make_profile(
                "ref",
                [f"TXN/2025/04/VCH{i:05d}" for i in range(100)],
                alphanumeric_mix_rate=1.0,
                is_low_cardinality=False,
            ),
            "created_at": self._make_profile(
                "created_at",
                [f"2025-04-{(i % 28) + 1:02d}" for i in range(100)],
                semantic_type="temporal",
                detected_pattern="iso_date",
                datetime_parse_rate=1.0,
            ),
            "customer_email": self._make_profile(
                "customer_email",
                [f"user{i}@example.com" for i in range(100)],
                detected_pattern="email",
            ),
            "customer_phone": self._make_profile(
                "customer_phone",
                [f"900000{i:04d}" for i in range(100)],
                detected_pattern="phone",
            ),
            "#": self._make_profile(
                "#",
                [str(i) for i in range(100)],
                detected_pattern="numeric_id",
                alphanumeric_mix_rate=0.0,
            ),
        }

        candidates = _substring_candidate_columns(profiles)
        assert [name for name, _ in candidates] == ["ref"]

    def test_substring_pair_cache_reuses_ngram_index(self, monkeypatch):
        calls = 0
        original = signals_module._build_ngram_index

        def wrapped(*args, **kwargs):
            nonlocal calls
            calls += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(signals_module, "_build_ngram_index", wrapped)

        long_refs = [f"TXN/2025/04/REF-{i:05d}-SETTLED" for i in range(100)]
        short_ids = [f"REF-{i:05d}" for i in range(100)]
        prof_long = self._make_profile("ref", long_refs)
        prof_short = self._make_profile("voucher_no", short_ids)
        cache = SubstringArtifactsCache()

        first = substring_containment(prof_long, prof_short, cache=cache)
        second = substring_containment(prof_long, prof_short, cache=cache)

        assert first > 0.9
        assert second == first
        assert calls == 1

    def test_end_to_end_substring_ranking(self):
        """Identifier pair with substring match should rank above measure pair.

        Mimics test10: ref contains embedded invoice numbers, debit/credit are amounts.
        """
        n = 50
        # Build short IDs and long references that embed them
        short_ids = [f"25-26/TP/{i:05d}" for i in range(1, n + 1)]
        long_refs = [f"BNK1/2025/04/{i:06d}-VB/29/02-{sid}-Payment" for i, sid in enumerate(short_ids, 1)]

        import random
        random.seed(42)
        amounts = [round(random.uniform(1000, 50000), 2) for _ in range(n)]

        df1 = pd.DataFrame({
            "ref": long_refs,
            "debit": amounts,
        })
        df2 = pd.DataFrame({
            "vch_no": short_ids,
            "credit": amounts,  # same amounts — high overlap
        })

        result = score_join_keys(df1, df2)
        assert len(result.candidates) > 0

        top = result.candidates[0]
        # The identifier pair (ref <-> vch_no) should rank first
        top_cols = (set(top.df1_columns), set(top.df2_columns))
        assert top_cols == ({"ref"}, {"vch_no"}), (
            f"Expected ref<->vch_no as top candidate, got "
            f"{top.df1_columns}<->{top.df2_columns}"
        )

    def test_substring_high_cardinality_sparse(self):
        """High-cardinality columns where sorted-head sampling would miss all matches.

        Simulates test10: short IDs (25-26/TP/00NNN) embedded in long refs
        (BNK1/2025/.../25-26/TP/00NNN-Payment). Sorted head of short side
        starts with '25-26/TP/00001', sorted head of long side starts with
        'BNK1/...' — independent sampling misses the relationship entirely.
        """
        n = 200
        short_ids = [f"25-26/TP/{i:05d}" for i in range(1, n + 1)]
        long_refs = [
            f"BNK1/2025/04/{i:06d}-VB/29/02-{sid}-Payment"
            for i, sid in enumerate(short_ids, 1)
        ]

        prof_short = self._make_profile("vch_no", short_ids)
        prof_long = self._make_profile("ref", long_refs)

        score = substring_containment(prof_long, prof_short)
        assert score > 0.5, f"Expected > 0.5, got {score}"

    def test_substring_identifier_subset_uses_long_side_coverage(self):
        """Embedded identifiers should still score strongly when only a subset is present.

        This mirrors cases like test7 where the larger file contains many more
        reference IDs, but nearly every row in the smaller file wraps one of
        those IDs with a system prefix/suffix.
        """
        matched_refs = [f"MPLPID_IN_{1000000 + i}" for i in range(100)]
        extra_refs = [f"MPLPID_IN_{2000000 + i}" for i in range(400)]
        merchant_ids = [f"mplgaming-{ref}-1" for ref in matched_refs]

        prof_merchant = self._make_profile("merchant_trxn_id", merchant_ids)
        prof_reference = self._make_profile("reference_id", matched_refs + extra_refs)

        score = substring_containment(prof_merchant, prof_reference)
        assert score > 0.9, f"Expected > 0.9, got {score}"

    def test_end_to_end_unknown_numeric_dampening(self):
        """Measure-like columns with semantic_type='unknown' should still be dampened.

        Columns like 'Unnamed: 6' may have dtype_category='string' but
        numeric_parse_rate ~1.0. They should be treated as measure-like
        and dampened when a credible identifier pair exists.
        """
        n = 50
        short_ids = [f"25-26/TP/{i:05d}" for i in range(1, n + 1)]
        long_refs = [f"BNK1/2025/04/{i:06d}-VB/29/02-{sid}-Payment" for i, sid in enumerate(short_ids, 1)]

        import random as _rng
        _rng.seed(99)
        amounts = [str(round(_rng.uniform(1000, 50000), 2)) for _ in range(n)]

        df1 = pd.DataFrame({
            "ref": long_refs,
            "unnamed_6": amounts,
        })
        df2 = pd.DataFrame({
            "vch_no": short_ids,
            "debit": amounts,  # same amounts — high overlap
        })

        result = score_join_keys(df1, df2)
        assert len(result.candidates) > 0

        # Identifier pair should rank first
        top = result.candidates[0]
        top_cols = (set(top.df1_columns), set(top.df2_columns))
        assert top_cols == ({"ref"}, {"vch_no"}), (
            f"Expected ref<->vch_no as top candidate, got "
            f"{top.df1_columns}<->{top.df2_columns}"
        )
