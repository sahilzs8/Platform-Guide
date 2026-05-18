"""Statistical join key identification for reconciliation.

Public API:
    score_join_keys(df1, df2) -> JoinKeyScoringResult
    format_hints(result) -> str
    format_multijoin_plan(result) -> str
    format_plan(result) -> dict
    format_statistical_hints(result) -> str

Implementation reference (weights, phases, formulas, examples):
    app/utils/join_key_scorer/SCORING.md
"""

from .scorer import score_join_keys
from .prompt_formatter import (
    format_hints,
    format_multijoin_plan,
    format_plan,
    format_statistical_hints,
    has_real_multijoin_strategy,
)
from .models import (
    CascadedJoinStrategy,
    CascadedJoinTier,
    ColumnProfile,
    JoinKeyScoringResult,
    ScoredJoinKeyCandidate,
    SignalBreakdown,
    TrialJoinMetrics,
)
from .synthetic_data import (
    SyntheticCascadeScenario,
    SyntheticScenarioExpectation,
    SyntheticTierExpectation,
    generate_synthetic_cascade_scenarios,
    iter_scenario_rows,
    write_synthetic_cascade_scenarios,
)

__all__ = [
    "score_join_keys",
    "format_hints",
    "format_statistical_hints",
    "format_multijoin_plan",
    "format_plan",
    "has_real_multijoin_strategy",
    "CascadedJoinStrategy",
    "CascadedJoinTier",
    "ColumnProfile",
    "JoinKeyScoringResult",
    "ScoredJoinKeyCandidate",
    "SignalBreakdown",
    "TrialJoinMetrics",
    "SyntheticCascadeScenario",
    "SyntheticScenarioExpectation",
    "SyntheticTierExpectation",
    "generate_synthetic_cascade_scenarios",
    "iter_scenario_rows",
    "write_synthetic_cascade_scenarios",
]
