"""Programmatic synthetic datasets for join-key cascade validation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class SyntheticTierExpectation:
    df1_columns: tuple[str, ...]
    df2_columns: tuple[str, ...]
    match_mode: str | None = None
    source: str | None = None


@dataclass(frozen=True)
class SyntheticScenarioExpectation:
    top1_df1_columns: tuple[str, ...]
    top1_df2_columns: tuple[str, ...]
    top1_match_mode: str | None = None
    min_tiers: int = 1
    max_tiers: int | None = None
    tiers: tuple[SyntheticTierExpectation, ...] = ()
    notes: str = ""


@dataclass
class SyntheticCascadeScenario:
    name: str
    description: str
    file1_name: str
    file2_name: str
    df1: pd.DataFrame
    df2: pd.DataFrame
    expectation: SyntheticScenarioExpectation

    def to_metadata(self) -> dict[str, object]:
        return {
            "name": self.name,
            "description": self.description,
            "file1_name": self.file1_name,
            "file2_name": self.file2_name,
            "df1_shape": [int(self.df1.shape[0]), int(self.df1.shape[1])],
            "df2_shape": [int(self.df2.shape[0]), int(self.df2.shape[1])],
            "expectation": asdict(self.expectation),
        }


def generate_synthetic_cascade_scenarios(seed: int = 7) -> list[SyntheticCascadeScenario]:
    """Build large-ish synthetic scenarios that exercise the cascade logic."""
    return [
        _build_test10_like_one_sided_gap(seed + 10),
        _build_test10_like_credit_date_fallback(seed + 15),
        _build_two_sided_identifier_then_date_amount(seed + 20),
        _build_low_gap_single_tier_control(seed + 30),
        _build_test7_like_embedded_subset(seed + 40),
        _build_test11_like_negative_control(seed + 50),
        _build_three_tier_full_cascade(seed + 60),
        _build_mixed_identifier_type_cascade(seed + 70),
        _build_staggered_null_composite_fallback(seed + 80),
        _build_large_scale_messy_ledger(seed + 90),
        _build_asymmetric_null_gap_cascade(seed + 100),
    ]


def write_synthetic_cascade_scenarios(
    output_dir: str | Path,
    *,
    seed: int = 7,
) -> list[dict[str, object]]:
    """Materialize all synthetic scenarios as CSV files plus a manifest."""
    base = Path(output_dir)
    base.mkdir(parents=True, exist_ok=True)

    manifest: list[dict[str, object]] = []
    for scenario in generate_synthetic_cascade_scenarios(seed=seed):
        scenario_dir = base / scenario.name
        scenario_dir.mkdir(parents=True, exist_ok=True)

        left_path = scenario_dir / scenario.file1_name
        right_path = scenario_dir / scenario.file2_name
        metadata_path = scenario_dir / "metadata.json"

        scenario.df1.to_csv(left_path, index=False)
        scenario.df2.to_csv(right_path, index=False)
        metadata = scenario.to_metadata()
        metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        manifest.append(metadata)

    (base / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _build_test10_like_one_sided_gap(seed: int) -> SyntheticCascadeScenario:
    rng = np.random.default_rng(seed)
    primary_count = 1128
    fallback_count = 721
    unmatched_right = 28

    voucher_ids = [f"25-26/TP/{i:05d}" for i in range(primary_count)]
    primary_dates = _date_strings(primary_count, start="2025-04-01", cycle=27)
    primary_credit = _money_series(primary_count, base=1100.0, amount_cycle=39, group_cycle=11)
    primary_dates_right = [
        primary_dates[(idx + 5) % primary_count] if (idx % 5) in {0, 1, 2} else date
        for idx, date in enumerate(primary_dates)
    ]

    fallback_dates = _date_strings(fallback_count, start="2025-06-01", cycle=19)
    fallback_credit = _money_series(fallback_count, base=2100.0, amount_cycle=31, group_cycle=9)

    df1 = pd.DataFrame(
        {
            "Ref": [
                f"BNK1/2025/{idx:06d}-{vch}-PAYMENT"
                for idx, vch in enumerate(voucher_ids, 1)
            ]
            + [None] * fallback_count,
            "Due Date": primary_dates + fallback_dates,
            "Credit": primary_credit + fallback_credit,
            "Debit": [np.nan] * primary_count + list(np.array(fallback_credit) + 17.5),
            "Narration": [
                f"Vendor payment batch {(idx % 24) + 1:02d}"
                for idx in range(primary_count)
            ]
            + [
                f"Bank receipt {idx:06d}"
                for idx in range(fallback_count)
            ],
            "Ledger Code": [f"L{(i % 13) + 1:02d}" for i in range(primary_count + fallback_count)],
        }
    )

    extra_dates = _date_strings(unmatched_right, start="2025-07-15", cycle=7)
    df2 = pd.DataFrame(
        {
            "Vch No.": voucher_ids + [None] * fallback_count + [None] * unmatched_right,
            "Date": primary_dates_right + [None] * fallback_count + [None] * unmatched_right,
            "Credit": primary_credit + [np.nan] * fallback_count + [np.nan] * unmatched_right,
            "Debit": [np.nan] * primary_count + list(np.array(fallback_credit) + 17.0) + [99.0] * unmatched_right,
            "Particulars": (
                ["Voucher"] * primary_count
                + [None] * fallback_count
                + [None] * unmatched_right
            ),
            "Vch Type": (
                ["Journal"] * primary_count
                + [None] * fallback_count
                + [None] * unmatched_right
            ),
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="test10_like_one_sided_gap",
        description=(
            "Embedded voucher IDs drive Tier 1, while rows with missing primary keys "
            "leave a substantial residual pool that should not outrank the primary key."
        ),
        file1_name="synthetic_ledger_left.csv",
        file2_name="synthetic_ledger_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Ref",),
            top1_df2_columns=("Vch No.",),
            top1_match_mode="substring",
            min_tiers=1,
            max_tiers=1,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Ref",),
                    df2_columns=("Vch No.",),
                    match_mode="substring",
                    source="ranked_candidate",
                ),
            ),
            notes="Embedded-key primary control modeled on the top-tier behavior from test10.",
        ),
    )


def _build_test10_like_credit_date_fallback(seed: int) -> SyntheticCascadeScenario:
    rng = np.random.default_rng(seed)
    primary_count = 1120
    fallback_count = 700
    unmatched_right = 37

    voucher_ids = [f"25-26/T10/{i:05d}" for i in range(primary_count)]
    primary_dates = _date_strings(primary_count, start="2025-04-01", cycle=29)
    shifted_primary_dates = [
        date if (idx % 5) == 0 else primary_dates[(idx + 7) % primary_count]
        for idx, date in enumerate(primary_dates)
    ]

    fallback_dates = _date_strings(fallback_count, start="2025-06-03", cycle=23)
    orphan_dates = _date_strings(unmatched_right, start="2025-07-18", cycle=9)
    left_primary_credit = [f"LCR-{idx % 61:03d}" for idx in range(primary_count)]
    right_primary_credit = [f"RCR-{idx % 61:03d}" for idx in range(primary_count)]
    fallback_credit = [f"CR-{idx % 47:03d}" for idx in range(fallback_count)]
    orphan_credit = [f"OR-{idx % 13:03d}" for idx in range(unmatched_right)]

    df1 = pd.DataFrame(
        {
            "Ref": [
                f"TRN/LEDGER/{idx:06d}/{voucher}/CLEARED"
                for idx, voucher in enumerate(voucher_ids, 1)
            ]
            + [None] * fallback_count,
            "Due Date": primary_dates + fallback_dates,
            "Credit": left_primary_credit + fallback_credit,
            "Debit": [np.nan] * primary_count + [f"DB-{idx % 47:03d}" for idx in range(fallback_count)],
            "Narration": (
                [f"Voucher posting batch {(idx % 41) + 1:02d}" for idx in range(primary_count)]
                + [f"Fallback ledger row {idx:06d}" for idx in range(fallback_count)]
            ),
            "Ledger Code": [f"GL{(idx % 31) + 1:03d}" for idx in range(primary_count + fallback_count)],
        }
    )

    df2 = pd.DataFrame(
        {
            "Vch No.": voucher_ids + [None] * fallback_count + [None] * unmatched_right,
            "Date": shifted_primary_dates + fallback_dates + orphan_dates,
            "Credit": right_primary_credit + fallback_credit + orphan_credit,
            "Debit": [np.nan] * primary_count + [f"DX-{idx % 47:03d}" for idx in range(fallback_count)] + [f"OD-{idx % 7:03d}" for idx in range(unmatched_right)],
            "Particulars": (
                ["Voucher"] * primary_count
                + [None] * fallback_count
                + [None] * unmatched_right
            ),
            "Vch Type": (
                ["Journal"] * primary_count
                + [None] * fallback_count
                + [None] * unmatched_right
            ),
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="test10_like_credit_date_fallback",
        description=(
            "A test10-style cascade where embedded voucher IDs are Tier 1 and rows with "
            "missing voucher references fall back to exact credit+date matching."
        ),
        file1_name="synthetic_t10_left.csv",
        file2_name="synthetic_t10_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Ref",),
            top1_df2_columns=("Vch No.",),
            top1_match_mode="substring",
            min_tiers=2,
            max_tiers=2,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Ref",),
                    df2_columns=("Vch No.",),
                    match_mode="substring",
                    source="ranked_candidate",
                ),
                SyntheticTierExpectation(
                    df1_columns=("Credit", "Due Date"),
                    df2_columns=("Credit", "Date"),
                    match_mode="exact",
                    source="synthesized_gap_fallback",
                ),
            ),
            notes="Test10-shaped multi-tier synthetic benchmark for credit+date fallback.",
        ),
    )


def _build_two_sided_identifier_then_date_amount(seed: int) -> SyntheticCascadeScenario:
    rng = np.random.default_rng(seed)
    primary_count = 9000
    fallback_count = 3200
    orphan_left = 580
    orphan_right = 1040

    primary_ids = [f"TXN-{i:07d}" for i in range(primary_count)]
    primary_dates = _date_strings(primary_count, start="2025-01-01", cycle=29)
    primary_amounts = _money_series(primary_count, base=150.0, amount_cycle=41, group_cycle=13)

    fallback_dates = _date_strings(fallback_count, start="2025-03-01", cycle=17)
    fallback_amounts = _money_series(fallback_count, base=450.0, amount_cycle=37, group_cycle=10)

    left_orphan_dates = _date_strings(orphan_left, start="2025-05-01", cycle=9)
    right_orphan_dates = _date_strings(orphan_right, start="2025-05-20", cycle=9)

    df1 = pd.DataFrame(
        {
            "Transaction ID": primary_ids + [None] * fallback_count + [None] * orphan_left,
            "Posting Date": primary_dates + fallback_dates + left_orphan_dates,
            "Net Amount": primary_amounts + fallback_amounts + [np.nan] * orphan_left,
            "RRN": [f"RRN{i:09d}" for i in range(primary_count)] + [None] * (fallback_count + orphan_left),
            "Narration": (
                [f"Primary payment {i:06d}" for i in range(primary_count)]
                + [None] * fallback_count
                + [None] * orphan_left
            ),
        }
    )

    df2 = pd.DataFrame(
        {
            "Txn ID": primary_ids + [None] * fallback_count + [None] * orphan_right,
            "Value Date": primary_dates + fallback_dates + right_orphan_dates,
            "Amount": primary_amounts + fallback_amounts + [np.nan] * orphan_right,
            "Approval Code": [f"APR{i:08d}" for i in range(primary_count)] + [None] * (fallback_count + orphan_right),
            "Description": (
                [f"Gateway settlement {i:06d}" for i in range(primary_count)]
                + [None] * fallback_count
                + [None] * orphan_right
            ),
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="two_sided_identifier_then_date_amount",
        description=(
            "Both files have a substantial transaction-id null gap, and the remaining "
            "reachable rows require an exact date+amount fallback."
        ),
        file1_name="synthetic_payments_left.csv",
        file2_name="synthetic_payments_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Transaction ID",),
            top1_df2_columns=("Txn ID",),
            top1_match_mode="substring",
            min_tiers=2,
            max_tiers=2,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Transaction ID",),
                    df2_columns=("Txn ID",),
                    match_mode="substring",
                    source="ranked_candidate",
                ),
                SyntheticTierExpectation(
                    df1_columns=("Posting Date", "Net Amount"),
                    df2_columns=("Value Date", "Amount"),
                    match_mode="exact",
                    source="synthesized_gap_fallback",
                ),
            ),
            notes="Validates two-sided null-gap fallback synthesis.",
        ),
    )


def _build_low_gap_single_tier_control(seed: int) -> SyntheticCascadeScenario:
    rng = np.random.default_rng(seed)
    rows_left = 3000
    rows_right = 3200
    nulls_left = 45
    nulls_right = 50

    left_ids = [f"PAY-{i:06d}" for i in range(rows_left - nulls_left)] + [None] * nulls_left
    right_ids = [f"PAY-{i:06d}" for i in range(rows_right - nulls_right)] + [None] * nulls_right

    df1 = pd.DataFrame(
        {
            "Payment ID": left_ids,
            "Posting Date": _date_strings(rows_left, start="2025-02-01", cycle=23),
            "Amount": _money_series(rows_left, base=75.0, amount_cycle=29, group_cycle=7),
            "Narration": [f"Control left {i:05d}" for i in range(rows_left)],
        }
    )
    df2 = pd.DataFrame(
        {
            "Payment Ref": right_ids,
            "Value Date": _date_strings(rows_right, start="2025-02-01", cycle=23),
            "Amount": _money_series(rows_right, base=75.0, amount_cycle=29, group_cycle=7),
            "Narration": [f"Control right {i:05d}" for i in range(rows_right)],
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="low_gap_single_tier_control",
        description=(
            "Primary identifier has a low null gap and should not trigger a second tier, "
            "even though date+amount columns are available."
        ),
        file1_name="synthetic_control_left.csv",
        file2_name="synthetic_control_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Payment ID",),
            top1_df2_columns=("Payment Ref",),
            top1_match_mode="substring",
            min_tiers=1,
            max_tiers=1,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Payment ID",),
                    df2_columns=("Payment Ref",),
                    match_mode="substring",
                    source="ranked_candidate",
                ),
            ),
            notes="Negative control for over-eager fallback assembly.",
        ),
    )


def _build_test7_like_embedded_subset(seed: int) -> SyntheticCascadeScenario:
    rng = np.random.default_rng(seed)
    matched_count = 28_508
    extra_right = 357_111

    matched_refs = [f"MPLPID_IN_{1_100_000 + i}" for i in range(matched_count)]
    extra_refs = [f"MPLPID_IN_{2_100_000 + i}" for i in range(extra_right)]

    df1 = pd.DataFrame(
        {
            "Merchant Trxn ID": [f"mplgaming-{ref}-1" for ref in matched_refs],
            "Easebuzz Trxn ID": [f"EZB{i:08d}" for i in range(matched_count)],
            "Transaction Reference Number": [f"TRX{i:09d}" for i in range(matched_count)],
            "Customer Phone": [f"90000{(i % 100000):05d}" for i in range(matched_count)],
            "Settlement Amount": _money_series(matched_count, base=95.0, amount_cycle=37, group_cycle=12),
        }
    )
    df2 = pd.DataFrame(
        {
            "reference_id": matched_refs + extra_refs,
            "id": [f"ID{i:09d}" for i in range(matched_count + extra_right)],
            "user_id": [f"USR{i:09d}" for i in range(matched_count + extra_right)],
            "amount": _money_series(matched_count + extra_right, base=95.0, amount_cycle=37, group_cycle=12),
            "dt": _date_strings(matched_count + extra_right, start="2025-01-01", cycle=31),
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="test7_like_embedded_subset",
        description=(
            "Large asymmetric identifier subset: the smaller file wraps IDs that appear "
            "verbatim inside a much larger reference_id population."
        ),
        file1_name="synthetic_subset_left.csv",
        file2_name="synthetic_subset_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Merchant Trxn ID",),
            top1_df2_columns=("reference_id",),
            top1_match_mode="substring",
            min_tiers=1,
            max_tiers=1,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Merchant Trxn ID",),
                    df2_columns=("reference_id",),
                    match_mode="substring",
                    source="ranked_candidate",
                ),
            ),
            notes="Large-string subset control modeled after test7.",
        ),
    )


def _build_test11_like_negative_control(seed: int) -> SyntheticCascadeScenario:
    rng = np.random.default_rng(seed)
    rows_left = 182
    rows_right = 8463

    payout_dates = _date_strings(rows_right, start="2025-08-01", cycle=31)
    df1 = pd.DataFrame(
        {
            "TRANSACTION ID": [f"BANKTXN{i:07d}" for i in range(rows_left)],
            "DATE": _date_strings(rows_left, start="2025-08-01", cycle=31),
            "VALUE DATE": _date_strings(rows_left, start="2025-08-02", cycle=31),
            "PARTICULARS": [f"PAYOUT {i:04d}" for i in range(rows_left)],
            "DEPOSITS": _money_series(rows_left, base=900.0, amount_cycle=23, group_cycle=8),
        }
    )
    df2 = pd.DataFrame(
        {
            "automatic_payout_effective_at": [f"{d}T10:15:00" for d in payout_dates],
            "balance_transaction_id": [f"BAL{i:08d}" for i in range(rows_right)],
            "source_id": [f"SRC{i:08d}" for i in range(rows_right)],
            "net": _money_series(rows_right, base=900.0, amount_cycle=23, group_cycle=8),
            "shipping_address_postal_code": [f"PC-{(i % 90) + 10:02d}-{(i % 800) + 100:03d}" for i in range(rows_right)],
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="test11_like_negative_control",
        description=(
            "Date-heavy negative control with no primary null gap; useful for checking "
            "that the cascade does not fabricate a fallback tier."
        ),
        file1_name="synthetic_bank_left.csv",
        file2_name="synthetic_stripe_like_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("DEPOSITS",),
            top1_df2_columns=("net",),
            top1_match_mode="exact",
            min_tiers=1,
            max_tiers=1,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("DEPOSITS",),
                    df2_columns=("net",),
                    match_mode="exact",
                    source="ranked_candidate",
                ),
            ),
            notes="Large no-null-gap control where the scorer should remain single-tier.",
        ),
    )


def _build_three_tier_full_cascade(seed: int) -> SyntheticCascadeScenario:
    """35 k rows exercising all 3 cascade tiers."""
    rng = np.random.default_rng(seed)
    tier1 = 21_000
    tier2 = 8_750
    tier3 = 3_500
    orphan = 1_750
    total = tier1 + tier2 + tier3 + orphan  # 35 000

    # --- Tier 1: exact-match identifier (non-null for tier1 only) ---
    invoice_ids = [f"INV-{i:07d}" for i in range(tier1)]

    # --- Tier 2: date + amount (non-null for tier1+tier2; noisy for tier1,
    #     matching for tier2; NULL for tier3+orphan) ---
    t2_dates = _date_strings(tier2, start="2025-04-01", cycle=31)
    t2_amounts = _money_series(tier2, base=500.0, amount_cycle=43, group_cycle=11)
    t1_dates_l = _date_strings(tier1, start="2025-01-01", cycle=29)
    t1_dates_r = _date_strings(tier1, start="2025-08-01", cycle=23)
    t1_amts_l = _money_series(tier1, base=200.0, amount_cycle=37, group_cycle=9)
    t1_amts_r = _money_series(tier1, base=1200.0, amount_cycle=41, group_cycle=7)

    # --- Tier 3: second identifier (non-null for tier3 only) ---
    claim_ids = [f"CLM-{i:07d}" for i in range(tier3)]

    df1 = pd.DataFrame(
        {
            "Invoice No": invoice_ids + [None] * (tier2 + tier3 + orphan),
            "Transaction Date": t1_dates_l + t2_dates + [None] * (tier3 + orphan),
            "Net Amount": t1_amts_l + t2_amounts + [np.nan] * (tier3 + orphan),
            "Claim Ref": [None] * (tier1 + tier2) + claim_ids + [None] * orphan,
        }
    )

    df2 = pd.DataFrame(
        {
            "Voucher No": invoice_ids + [None] * (tier2 + tier3 + orphan),
            "Value Date": t1_dates_r + t2_dates + [None] * (tier3 + orphan),
            "Settlement Amount": t1_amts_r + t2_amounts + [np.nan] * (tier3 + orphan),
            "Receipt No": [None] * (tier1 + tier2) + claim_ids + [None] * orphan,
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="three_tier_full_cascade",
        description=(
            "First scenario to exercise all 3 cascade tiers: exact-match identifier, "
            "date+amount synthesized fallback, then a second identifier for residual rows."
        ),
        file1_name="synthetic_three_tier_left.csv",
        file2_name="synthetic_three_tier_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Invoice No",),
            top1_df2_columns=("Voucher No",),
            top1_match_mode="substring",
            min_tiers=2,
            max_tiers=3,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Invoice No",),
                    df2_columns=("Voucher No",),
                    match_mode="substring",
                    source="ranked_candidate",
                ),
                SyntheticTierExpectation(
                    df1_columns=("Claim Ref",),
                    df2_columns=("Receipt No",),
                    source="ranked_candidate",
                ),
            ),
            notes=(
                "Cascade evaluates ranked candidates before synthesized fallbacks, "
                "so Claim Ref (exact match, high confidence) is Tier 2. "
                "Tier 3 (date+amount composite) may follow as synthesized_gap_fallback."
            ),
        ),
    )


def _build_mixed_identifier_type_cascade(seed: int) -> SyntheticCascadeScenario:
    """32 k rows: both tiers from ranked_candidate via different identifier columns."""
    rng = np.random.default_rng(seed)
    tier1 = 22_400
    tier2 = 8_000
    orphan = 1_600
    total = tier1 + tier2 + orphan  # 32 000

    # Tier 1: Employee ID (exact match, same format both files)
    emp_ids = [f"EMP-{i:06d}" for i in range(tier1)]

    # Tier 2: Payroll Ref (matching format)
    payroll_t2 = [f"PAY-{i:06d}" for i in range(tier2)]

    # Tier 1: Payroll Ref (non-matching format per file)
    payroll_t1_l = [f"PR/2026/{i:05d}" for i in range(tier1)]
    payroll_t1_r = [f"SAL/2026/{i:05d}" for i in range(tier1)]

    df1 = pd.DataFrame(
        {
            "Employee ID": emp_ids + [None] * (tier2 + orphan),
            "Payroll Ref": payroll_t1_l + payroll_t2 + [None] * orphan,
            "Department": [f"DEPT{(i % 8) + 1}" for i in range(total)],
            "Grade": [f"G{(i % 15) + 1}" for i in range(total)],
        }
    )

    df2 = pd.DataFrame(
        {
            "Staff ID": emp_ids + [None] * (tier2 + orphan),
            "Salary Ref": payroll_t1_r + payroll_t2 + [None] * orphan,
            "Division": [f"DIV{(i % 8) + 1}" for i in range(total)],
            "Band": [f"B{(i % 15) + 1}" for i in range(total)],
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="mixed_identifier_type_cascade",
        description=(
            "Both tiers from ranked_candidate using different identifier columns: "
            "employee-ID primary, payroll-ref fallback with format divergence."
        ),
        file1_name="synthetic_hr_left.csv",
        file2_name="synthetic_hr_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Employee ID",),
            top1_df2_columns=("Staff ID",),
            top1_match_mode="substring",
            min_tiers=2,
            max_tiers=2,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Employee ID",),
                    df2_columns=("Staff ID",),
                    match_mode="substring",
                    source="ranked_candidate",
                ),
                SyntheticTierExpectation(
                    df1_columns=("Payroll Ref",),
                    df2_columns=("Salary Ref",),
                    source="ranked_candidate",
                ),
            ),
            notes=(
                "Validates ranked-candidate fallback with a second identifier column "
                "whose format diverges outside the fallback pool."
            ),
        ),
    )


def _build_staggered_null_composite_fallback(seed: int) -> SyntheticCascadeScenario:
    """36 k rows: staggered nulls in composite columns drive date+amount selection."""
    rng = np.random.default_rng(seed)
    primary = 25_200
    fb_both = 4_500
    fb_acct_only = 1_800
    fb_period_only = 1_800
    fb_neither = 900
    orphan = 1_800
    total = primary + fb_both + fb_acct_only + fb_period_only + fb_neither + orphan  # 36 000
    fallback_total = fb_both + fb_acct_only + fb_period_only + fb_neither  # 9 000

    # --- Tier 1: exact-match journal-entry IDs ---
    journal_ids = [f"JE-{i:06d}" for i in range(primary)]

    # --- All fallback rows get matching date+amount (Tier 2) ---
    fb_dates = _date_strings(fallback_total, start="2025-05-01", cycle=31)
    fb_amounts = _money_series(fallback_total, base=750.0, amount_cycle=47, group_cycle=13)

    # Noisy date+amount for primary rows
    pri_dates_l = _date_strings(primary, start="2025-01-01", cycle=29)
    pri_dates_r = _date_strings(primary, start="2025-08-10", cycle=23)
    pri_amts_l = _money_series(primary, base=300.0, amount_cycle=37, group_cycle=9)
    pri_amts_r = _money_series(primary, base=1100.0, amount_cycle=41, group_cycle=7)

    # Random (non-matching) date+amount for orphan rows
    orph_dates_l = _date_strings(orphan, start="2025-09-01", cycle=7)
    orph_dates_r = _date_strings(orphan, start="2025-11-15", cycle=11)
    orph_amts_l = _money_series(orphan, base=2000.0, amount_cycle=19, group_cycle=5)
    orph_amts_r = _money_series(orphan, base=3000.0, amount_cycle=23, group_cycle=7)

    # --- Staggered Account Code ---
    # Shared (matching) for fb_both + fb_acct_only; null elsewhere
    acct_shared = [f"ACC-{i:05d}" for i in range(fb_both + fb_acct_only)]
    acct_l_primary = [f"ACCL-{i:05d}" for i in range(primary)]
    acct_r_primary = [f"ACCR-{i:05d}" for i in range(primary)]

    # --- Staggered Period Ref ---
    # Shared (matching) for fb_both + fb_period_only; null elsewhere
    period_shared_both = [f"PR-{i:05d}" for i in range(fb_both)]
    period_shared_ponly = [f"PR-{fb_both + i:05d}" for i in range(fb_period_only)]
    period_l_primary = [f"PRL-{i:05d}" for i in range(primary)]
    period_r_primary = [f"PRR-{i:05d}" for i in range(primary)]

    df1 = pd.DataFrame(
        {
            "Journal Entry No": journal_ids + [None] * (fallback_total + orphan),
            "Posting Date": pri_dates_l + fb_dates + orph_dates_l,
            "Amount": pri_amts_l + fb_amounts + orph_amts_l,
            "Account Code": (
                acct_l_primary
                + acct_shared[:fb_both]
                + acct_shared[fb_both:]
                + [None] * fb_period_only
                + [None] * fb_neither
                + [None] * orphan
            ),
            "Period Ref": (
                period_l_primary
                + period_shared_both
                + [None] * fb_acct_only
                + period_shared_ponly
                + [None] * fb_neither
                + [None] * orphan
            ),
            "Entity Code": [f"E{(i % 10) + 1:02d}" for i in range(total)],
        }
    )

    df2 = pd.DataFrame(
        {
            "Entry Ref": journal_ids + [None] * (fallback_total + orphan),
            "Value Date": pri_dates_r + fb_dates + orph_dates_r,
            "Settlement Amount": pri_amts_r + fb_amounts + orph_amts_r,
            "GL Account": (
                acct_r_primary
                + acct_shared[:fb_both]
                + acct_shared[fb_both:]
                + [None] * fb_period_only
                + [None] * fb_neither
                + [None] * orphan
            ),
            "Fiscal Period": (
                period_r_primary
                + period_shared_both
                + [None] * fb_acct_only
                + period_shared_ponly
                + [None] * fb_neither
                + [None] * orphan
            ),
            "Company": [f"CO{(i % 10) + 1:02d}" for i in range(total)],
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="staggered_null_composite_fallback",
        description=(
            "Composite Account+Period has staggered ~30% individual nulls; "
            "date+amount composite wins Tier 2 because it covers the full fallback pool."
        ),
        file1_name="synthetic_journal_left.csv",
        file2_name="synthetic_journal_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Journal Entry No",),
            top1_df2_columns=("Entry Ref",),
            min_tiers=2,
            max_tiers=3,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Journal Entry No",),
                    df2_columns=("Entry Ref",),
                    source="ranked_candidate",
                ),
            ),
            notes=(
                "Validates that staggered nulls in Account+Period (50% both-present) "
                "cause the cascade to prefer date+amount (100% fallback coverage) over "
                "the staggered Account+Period composite."
            ),
        ),
    )


def _build_large_scale_messy_ledger(seed: int) -> SyntheticCascadeScenario:
    """40 k rows: dimension noise, monotonic balances, competing fallbacks."""
    rng = np.random.default_rng(seed)
    primary = 24_000
    fallback_a = 8_000
    fallback_b = 4_000
    orphan = 4_000
    total = primary + fallback_a + fallback_b + orphan  # 40 000

    # --- Tier 1: embedded bank ref ---
    bank_refs = [f"BNK-{i:07d}" for i in range(primary)]

    # --- Tier 2: Cheque No (matching for fallback_a) ---
    cheque_t2 = [f"CHQ-{i:07d}" for i in range(fallback_a)]
    cheque_pri_l = [f"CHL-{i:07d}" for i in range(primary)]
    cheque_pri_r = [f"CHR-{i:07d}" for i in range(primary)]

    # --- Fallback B: matching date + amount ---
    fb_b_dates = _date_strings(fallback_b, start="2025-07-01", cycle=31)
    fb_b_amounts = _money_series(fallback_b, base=800.0, amount_cycle=43, group_cycle=11)

    # Noisy dates/amounts for primary + fallback_a
    pri_dates_l = _date_strings(primary, start="2025-01-01", cycle=29)
    pri_dates_r = _date_strings(primary, start="2025-08-15", cycle=23)
    pri_amts_l = _money_series(primary, base=200.0, amount_cycle=37, group_cycle=9)
    pri_amts_r = _money_series(primary, base=1300.0, amount_cycle=41, group_cycle=7)
    fa_dates_l = _date_strings(fallback_a, start="2025-04-01", cycle=19)
    fa_dates_r = _date_strings(fallback_a, start="2025-10-20", cycle=17)
    fa_amts_l = _money_series(fallback_a, base=500.0, amount_cycle=31, group_cycle=8)
    fa_amts_r = _money_series(fallback_a, base=1600.0, amount_cycle=29, group_cycle=7)

    # Orphan: random dates, NaN amounts
    orph_dates_l = _date_strings(orphan, start="2025-09-01", cycle=7)
    orph_dates_r = _date_strings(orphan, start="2025-11-10", cycle=11)

    # --- Noise columns ---
    branch_codes = [f"BR-{(i % 15) + 1:02d}" for i in range(total)]
    acct_types_l = [["Current", "Savings", "FD", "RD", "Loan"][i % 5] for i in range(total)]
    acct_types_r = [["Chequing", "Deposit", "Term", "Recurring", "Credit"][i % 5] for i in range(total)]
    running_bal_l = [round(10_000 + i * 1.37, 2) for i in range(total)]
    running_bal_r = [round(50_000 + i * 2.53, 2) for i in range(total)]

    df1 = pd.DataFrame(
        {
            "Bank Ref No": bank_refs + [None] * (fallback_a + fallback_b + orphan),
            "Cheque No": cheque_pri_l + cheque_t2 + [None] * (fallback_b + orphan),
            "Transaction Date": pri_dates_l + fa_dates_l + fb_b_dates + orph_dates_l,
            "Debit Amount": pri_amts_l + fa_amts_l + fb_b_amounts + [np.nan] * orphan,
            "Branch Code": branch_codes,
            "Account Type": acct_types_l,
            "Running Balance": running_bal_l,
        }
    )

    df2 = pd.DataFrame(
        {
            "Txn Reference": bank_refs + [None] * (fallback_a + fallback_b + orphan),
            "Instrument No": cheque_pri_r + cheque_t2 + [None] * (fallback_b + orphan),
            "Value Date": pri_dates_r + fa_dates_r + fb_b_dates + orph_dates_r,
            "Credit Amount": pri_amts_r + fa_amts_r + fb_b_amounts + [np.nan] * orphan,
            "Branch": branch_codes,
            "Account Category": acct_types_r,
            "Closing Balance": running_bal_r,
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="large_scale_messy_ledger",
        description=(
            "Realistic noise at scale: dimension traps (branch/account type), "
            "monotonic balances, and competing viable fallbacks."
        ),
        file1_name="synthetic_messy_bank_left.csv",
        file2_name="synthetic_messy_bank_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Bank Ref No",),
            top1_df2_columns=("Txn Reference",),
            min_tiers=2,
            max_tiers=3,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Bank Ref No",),
                    df2_columns=("Txn Reference",),
                    source="ranked_candidate",
                ),
                SyntheticTierExpectation(
                    df1_columns=("Cheque No",),
                    df2_columns=("Instrument No",),
                    source="ranked_candidate",
                ),
            ),
            notes=(
                "Validates dimension-column noise resistance and correct selection of "
                "Cheque No over Branch Code / Account Type / Running Balance."
            ),
        ),
    )


def _build_asymmetric_null_gap_cascade(seed: int) -> SyntheticCascadeScenario:
    """35 k rows: one-sided null gap validates _active_min asymmetric handling."""
    rng = np.random.default_rng(seed)
    both_present = 21_700
    df1_null_only = 10_500
    both_null = 1_750
    orphan = 1_050
    total = both_present + df1_null_only + both_null + orphan  # 35 000

    # --- Tier 1: PO numbers ---
    po_both = [f"PO-{i:07d}" for i in range(both_present)]
    po_df2_only = [f"PO-{both_present + i:07d}" for i in range(df1_null_only)]

    # --- Tier 2: shared date + amount for df1-null and both-null strata ---
    t2_count = df1_null_only + both_null  # 12 250
    t2_dates = _date_strings(t2_count, start="2025-06-01", cycle=31)
    t2_amounts = _money_series(t2_count, base=650.0, amount_cycle=43, group_cycle=11)

    # Noisy date+amount for both-present rows
    bp_dates_l = _date_strings(both_present, start="2025-01-01", cycle=29)
    bp_dates_r = _date_strings(both_present, start="2025-08-01", cycle=23)
    bp_amts_l = _money_series(both_present, base=200.0, amount_cycle=37, group_cycle=9)
    bp_amts_r = _money_series(both_present, base=1200.0, amount_cycle=41, group_cycle=7)

    # Orphan: random
    orph_dates_l = _date_strings(orphan, start="2025-09-01", cycle=7)
    orph_dates_r = _date_strings(orphan, start="2025-11-20", cycle=11)

    df1 = pd.DataFrame(
        {
            "Purchase Order": (
                po_both + [None] * df1_null_only + [None] * both_null + [None] * orphan
            ),
            "Invoice Date": bp_dates_l + t2_dates + orph_dates_l,
            "Invoice Amount": bp_amts_l + t2_amounts + [np.nan] * orphan,
            "Vendor Code": [f"V{(i % 200) + 1:03d}" for i in range(total)],
        }
    )

    df2 = pd.DataFrame(
        {
            "PO Number": (
                po_both + po_df2_only + [None] * both_null + [None] * orphan
            ),
            "Bill Date": bp_dates_r + t2_dates + orph_dates_r,
            "Bill Amount": bp_amts_r + t2_amounts + [np.nan] * orphan,
            "Supplier ID": [f"S{(i % 200) + 1:03d}" for i in range(total)],
        }
    )

    df1 = _shuffle(df1, rng)
    df2 = _shuffle(df2, rng)

    return SyntheticCascadeScenario(
        name="asymmetric_null_gap_cascade",
        description=(
            "One-sided null gap (df1: ~38% null, df2: ~8% null) validates "
            "_active_min and asymmetric gap handling in cascade assembly."
        ),
        file1_name="synthetic_po_left.csv",
        file2_name="synthetic_po_right.csv",
        df1=df1,
        df2=df2,
        expectation=SyntheticScenarioExpectation(
            top1_df1_columns=("Purchase Order",),
            top1_df2_columns=("PO Number",),
            min_tiers=1,
            max_tiers=3,
            tiers=(
                SyntheticTierExpectation(
                    df1_columns=("Purchase Order",),
                    df2_columns=("PO Number",),
                    source="ranked_candidate",
                ),
            ),
            notes=(
                "Validates asymmetric gap handling: df1 has a large null gap (38%) "
                "while df2 has a small gap (8%). Tier 2 should be synthesized "
                "date+amount fallback covering the df1 null-gap rows."
            ),
        ),
    )


def _date_strings(count: int, *, start: str, cycle: int) -> list[str]:
    base = pd.Timestamp(start)
    return [
        str((base + pd.Timedelta(days=i % cycle)).date())
        for i in range(count)
    ]


def _money_series(
    count: int,
    *,
    base: float,
    amount_cycle: int,
    group_cycle: int,
) -> list[float]:
    return [
        round(base + (i % amount_cycle) * 13.75 + ((i // amount_cycle) % group_cycle) * 0.5, 2)
        for i in range(count)
    ]


def _shuffle(df: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    if df.empty:
        return df
    order = rng.permutation(len(df))
    return df.iloc[order].reset_index(drop=True)


def iter_scenario_rows(scenarios: Iterable[SyntheticCascadeScenario]) -> list[tuple[str, int, int]]:
    """Lightweight helper for reporting shapes."""
    return [
        (scenario.name, int(scenario.df1.shape[0]), int(scenario.df2.shape[0]))
        for scenario in scenarios
    ]
