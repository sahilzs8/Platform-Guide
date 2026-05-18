# Join key scorer — implementation reference

This document describes how `[score_join_keys](scorer.py)` ranks join candidates between two DataFrames: formulas, weights, phase order, and worked examples. Values are tied to the code in `[signals.py](signals.py)`, `[scorer.py](scorer.py)`, `[trial_join.py](trial_join.py)`, `[prefilter.py](prefilter.py)`, `[composite.py](composite.py)`, and `[cascade.py](cascade.py)`. If behavior changes, update this file and the tests listed under [Regression anchors](#regression-anchors).

## Purpose and scope

- **In scope:** `[JoinKeyScoringResult](models.py)` — ranked `[ScoredJoinKeyCandidate](models.py)` rows, optional `[CascadedJoinStrategy](models.py)`, column profiles, and metadata (`pairs_evaluated`, `prefilter_candidate_pairs`, etc.).
- **Out of scope (brief):** LLM-facing copy in `[prompt_formatter.py](prompt_formatter.py)` (how hints are formatted, not the scoring math).

---

## End-to-end pipeline

```mermaid
flowchart TD
  P1[Phase 1: Profile columns]
  P2[Phase 2: Score column pairs]
  P3[Phase 3: Composite keys optional]
  P4[Phase 4: Trial join top 10]
  P44[Phases 4.4 to 4.7: Boost and dampen]
  P5[Phase 5: Rank, margins, recommendations]
  P6[Cascade strategy assembly]
  P1 --> P2
  P2 --> P3
  P3 --> P4
  P4 --> P44
  P44 --> P5
  P5 --> P6
```



1. **Profile** each column (`[profiler.profile_dataframe](profiler.py)`) into a `[ColumnProfile](models.py)`.
2. **Score** pairs (all pairs on small tables; prefiltered union of strategies when `m*n > 200`).
3. **Composites** (optional): 2-column keys from combinations of top singles when triggers fire.
4. **Trial join** the top **10** candidates (DuckDB): blend signal with `trial_score`, then apply explosion / measure dampening.
5. **4.4–4.7:** Identifier boost (**Phase 4.4** never lowers confidence vs pre–4.4), measure demotion when identifiers exist, demote “exact” pairs with no empirical support (when implemented), demote temporal-only single-column pairs.
6. **Sort** and assign `recommendation` / `confidence_margin` / `transforms_needed`.
7. **Cascade** (`[build_cascade_strategy](cascade.py)`): multi-tier join plan with gap-aware fallbacks.

---

## Phase 1 — Column profiling

`[ColumnProfile](models.py)` holds dtypes, null rates, uniqueness, entropy, semantic classification (`identifier`, `measure`, `dimension`, `temporal`, `unknown`), `canonical_values` / `raw_unique_values`, pattern detection, etc. Signals consume these fields; see `[profiler.py](profiler.py)` for how they are populated.

### ERP / reference-style identifier bump

Semantic roles are chosen from clipped role scores (`identifier`, `measure`, `dimension`, `temporal`). For **medium uniqueness** (**0.25 ≤ `uniqueness_ratio` < 0.50**), many ERP-style “Reference” columns look heterogeneous to `_detect_pattern` (mixed free text, document codes, and IDs). When **`dtype_category == "string"`**, **`alphanumeric_mix_rate ≥ 0.45`**, and **`entropy ≥ 0.75`**, the profiler adds **`+0.22`** to the **`identifier_score`** band for that uniqueness range (see [`_infer_semantic_role`](profiler.py)). That nudges such columns toward **`identifier`** instead of defaulting to **`unknown`**, which improves identifier-aware signals and Phase 4.4 eligibility downstream.

---

## Phase 2 — Pairwise signal score

### Weight table (`SIGNAL_WEIGHTS`)

Defined in `[signals.py](signals.py)`. Weights **sum to 1.0**.


| Signal                       | Weight |
| ---------------------------- | ------ |
| `name_similarity`            | 0.07   |
| `value_overlap_jaccard`      | 0.14   |
| `directional_containment`    | 0.13   |
| `pattern_match`              | 0.10   |
| `cardinality_compatibility`  | 0.08   |
| `entropy_penalty`            | 0.09   |
| `type_compatibility`         | 0.07   |
| `distribution_similarity`    | 0.07   |
| `null_profile_compatibility` | 0.06   |
| `transform_aware_match`      | 0.07   |
| `semantic_role_penalty`      | 0.12   |


### Master formula

For the **11 weighted** signals:


\text{signal} = \sum_i (\text{raw}_i \cdot w_i)


Each `raw_i` is clamped to `[0, 1]`.

**Auxiliary:** `substring_containment` is computed and attached as a `[SignalBreakdown](models.py)` with `**weight = 0`** and `weighted_score = 0` (`[substring_signal](signals.py)`). It does not enter the sum but drives `match_mode`, trial-join exceptions, and Phase 4.4.

### Signal summaries (see code for full detail)


| Signal                      | Role                                                                                                                                                                     |
| --------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `name_similarity`           | `max(seq_ratio, 0.7*token_jaccard + 0.3*token_containment)` after camelCase-aware tokenization.                                                                          |
| `value_overlap_jaccard`     | Jaccard on `canonical_values`, multiplied by `_uniqueness_reliability`.                                                                                                  |
| `directional_containment`   | |intersection| / min(|A|,|B|) on canonical sets, × `_uniqueness_reliability`.                                                                                            |
| `_uniqueness_reliability`   | Piecewise factor from max uniqueness ratio: e.g. <0.02 → 0.05, <0.05 → 0.15, <0.10 → 0.35, <0.20 → 0.60, else 1.0 (special case: empty stats → 1.0 for synthetic tests). |
| `pattern_match`             | Same `detected_pattern` and pattern match rates → 0.5 / 0.0 / 0.6 / 1.0 tiers.                                                                                           |
| `cardinality_compatibility` | 1 -                                                                                                                                                                      |
| `entropy_penalty`           | Low entropy on both sides → lower score (penalize tiny categorical overlap).                                                                                             |
| `type_compatibility`        | Same `dtype_category` → 1.0; selected cross-types → partial; else 0.                                                                                                     |
| `distribution_similarity`   | Numeric: histogram intersection; string: top-20 value overlap; datetime: range overlap; × `_uniqueness_reliability`.                                                     |
| `transform_aware_match`     | \max(0, \text{canonical Jaccard} - \text{raw Jaccard}) on unique sets.                                                                                                   |
| `semantic_role_penalty`     | Base score by semantic pair (e.g. identifier–identifier high; measure–measure low), blended with `neutral=0.60` when semantic confidence is low.                         |
| `substring_containment`     | Short-side values found as substrings on long side (n-gram index); auxiliary only.                                                                                       |


`match_mode` on the candidate is `"substring"` if `substring_containment` raw > 0.5, else `"exact"` (`[_match_mode_from_candidate](scorer.py)`).

### Small vs large table path

- **Small:** `m * n ≤ PREFILTER_MIN_PAIRS` (**200**): evaluate **every** pair with `[score_pair](signals.py)` (all 11 weighted signals + substring auxiliary in one pass).
- **Large:** `m * n > 200`:
  1. **Layer 1:** `[generate_candidate_pairs](prefilter.py)` (union of value overlap, name tokens, pattern, identifier cross-product, substring candidates).
  2. `[score_pair_profile_only](signals.py)`: same signals **except** `distribution_similarity` — the active weights sum to **0.93** (the 0.07 for distribution is omitted from the partial sum).
  3. **Layer 2:** Sort by that score; for the top `**max(50, m+n)`** pairs, append `[compute_distribution_signal](signals.py)` and set
    `confidence = profile_score + distribution_weighted` (`[scorer.py](scorer.py)` ~225–237).

Prefilter **does not** change the formula for a scored pair; it only limits *which* pairs are scored.

---

## Phase 3 — Composite keys

Triggered when `[should_search_composites](scorer.py)` is true (e.g. max single score < 0.75, or top pair both low-uniqueness; large tables additionally require two strong non-overlapping singles and skip some “plausible primary identifier” cases — see code).

`[discover_composites](composite.py)` combines **non-overlapping** columns from the **top 5** singles (pairs of indices). Tuple score:


\text{compositescore} = 0.4 \cdot \text{Jaccard} + 0.6 \cdot \text{containment}


on canonical tuple sets. Then `trial_join`, blend `**0.85 * score + 0.15 * trial_score`**, multiply by semantic / explosion factors as in `composite.py`.

---

## Phase 4 — Trial join and `trial_score`

`[trial_join](trial_join.py)` builds canonical join keys, registers two single-column tables in DuckDB, and aggregates key-level stats.

Definitions (see `[TrialJoinMetrics](models.py)`):

- `**match_rate**` = `matched_key_count / min(unique_keys_1, unique_keys_2)` (unique-key overlap notion).
- `**min_side_coverage**` = min(matched rows on side1 / len1, matched rows on side2 / len2).
- `**explosion_ratio**` = `joined_rows / max(len_1, len_2)` (Cartesian product of duplicate keys).
- `**unmatched_pct**` = unmatched rows / total rows on both sides.
- `**one_to_one_ratio**` = share of matched keys that are 1:1 on both sides.

`**trial_score**` (`[_trial_join_duckdb](trial_join.py)`):


\begin{aligned}
\text{trialscore} =\ &0.40 \cdot \text{minsidecoverage} 
&+ 0.25 \cdot \bigl(1 - \min(\max(\text{explosionratio} - 1,\ 0),\ 1)\bigr) 
&+ 0.25 \cdot (1 - \text{unmatchedpct}) 
&+ 0.10 \cdot \text{onetooneratio}
\end{aligned}


If no keys match, metrics are zeroed and `trial_score = 0`.

### Blend after trial (top 10 candidates)

Let `score` be the pre–Phase-4 confidence (signal sum after large-path distribution, or composite’s pre-blend as applicable).

- **Default:**  
`confidence = 0.85 * score + 0.15 * trial_score`
- **Substring escape hatch:** if `substring_containment > 0.5` **and** `match_rate == 0` (equality join finds no key matches for embedded IDs):  
`confidence = score` (do not blend in a misleading zero `trial_score`).

### Post-trial match-rate demotion (Option A)

After the blend (and explosion dampening), if there exists any **trial-validated** candidate with `match_mode == "exact"` and `match_rate > 0`, then any **trial-validated** candidate with `match_mode == "exact"` and `match_rate == 0` is capped **just below** the best non-zero-match candidate:

- `cap = best_nonzero_match_confidence - 1e-6`
- `confidence = min(confidence, cap)`

This is a **tie-breaker** intended to prevent a “clean-looking” profile-only pair that produces **zero** exact matches from outranking a candidate that demonstrably matches keys.

### Explosion dampening (all top-10 trial candidates)

If `explosion_ratio > 2.0` **and** `one_to_one_ratio < 0.2`:


\text{damp} = \max\bigl(0.5,\ 1.0 - 0.1 \cdot (\text{explosionratio} - 2.0)\bigr),\quad
\text{confidence} \mathrel{*}= \text{damp}


### Measure–measure dampening

If **both** columns are `[_is_measure_like](scorer.py)` and trial metrics show bad joins:

- If relationship is `N:M` and `explosion_ratio > 2.0`: multiply confidence by **0.70**.
- If `unmatched_pct > 0.35`: multiply by **0.75**.

---

## Phases 4.4–4.6 — Post-processing

### 4.4 — Identifier–identifier boost

Only when both semantics are `identifier` and the candidate is a single-column pair.

1. Start `boost = 1.0`.
2. Add to `boost` by bands of `max(directional_containment, value_overlap_jaccard)`: >0.5 → +0.15; >0.2 → +0.10; >0.05 → +0.05.
3. Add by average semantic confidence: >0.80 → +0.08; >0.65 → +0.05.
4. Add name similarity tie-break: ≥0.8 → +0.05; ≥0.6 → +0.03.
5. Multiply `boost` by substring tiers: >0.75 → ×1.20; >0.50 → ×1.12; >0.25 → ×1.06.

**Coverage cap:**  
`coverage = min_side_coverage` from trial unless `trial_join_metrics` is missing or `match_rate == 0` (then treat coverage as **1.0** for cap purposes).  
`max_allowed = min(1.0, coverage + 0.20)`  

Let `pre` be confidence **before** this step (post–Phase 4 blend and earlier dampening). Compute `capped_boost = min(max_allowed, pre * boost)`, then:

`confidence = max(pre, capped_boost)`

Phase 4.4 is a **boost** path: it must **not reduce** confidence versus `pre` (e.g. when a column moves from `reference`-like semantics to **`identifier`** and the multiplicative cap would otherwise land below `pre`).

Diagnostics: set env `JOIN_KEY_SCORER_LOG_PHASE44` to `1`, `all`, or `focus` (only `Order ID` ↔ `Sale Order Number`) to print a line with `pre`, `trial_score`, `match_rate`, `min_side_coverage`, `boost`, `max_allowed`, `post`.

**Design note:** Confidence can reach **1.0** when cap allows, Phase-4 pre-boost is strong, and multiplicative substring boost stacks — unlike older “legacy” expectations of a lower ceiling (~0.907) mentioned in code comments.

### 4.5 — Demote measure–measure when identifiers exist

If any candidate in the **top 50** is a credible **identifier–identifier** pair (`confidence > 0.45` and overlap/substring/name thresholds), then **measure–measure** pairs get `confidence *= 0.25` (or **0.15** if column names are identical case-insensitive).

### 4.6 — Demote “exact” with no empirical support

For `match_mode == "exact"` and `_empirical_support == 0` (no overlap, containment, transform match, substring, or trial match rate), cap confidence at **0.45**, with extra multipliers for **generic** identifier names (`id` / token sets — see `[_is_generic_identifier_name](scorer.py)`).

### 4.7 — Demote temporal-only single-column pairs

Single-column **date↔date** (or temporal-like↔temporal-like) pairs are often weak reconciliation keys: they overlap on distribution and trial metrics but should not outrank document/voucher identifiers or amounts. After Phase 4.6 (if present), for each **non-composite** candidate with **one column per side**, if **both** columns are temporal-like (`[is_temporal_like_profile](signals.py)` — same rule as substring exclusion: datetime dtype, `semantic_type == temporal`, or high date-parse rate / ISO-US date patterns), multiply `confidence` by **`TEMPORAL_ONLY_SINGLE_PAIR_DAMP`** (**0.20** in `[scorer.py](scorer.py)`), then re-sort.

**Exempt:** **Composite** keys (multiple columns per side), including date + identifier tuples.

---

## Phase 5 — Recommendations and margins

- `**recommendation`:** `strong` if `confidence > 0.75`; `moderate` if `> 0.50`; `weak` if `> 0.30` (else weak bucket).
- **Ambiguous:** for ranks **0 and 1**, if `confidence_margin < 0.10` and `confidence > 0.30` → `ambiguous`.
- `**confidence_margin`:** rank-0 vs rank-1 gap for the top candidate; for others, gap to the previous rank.
- `**transforms_needed`:** `[detect_transforms_needed](transforms.py)` on raw/canonical uniques.

---

## Cascade strategy (`build_cascade_strategy`)

Defaults in `[cascade.py](cascade.py)`:


| Constant                            | Default | Meaning (high level)                                        |
| ----------------------------------- | ------- | ----------------------------------------------------------- |
| `DEFAULT_NULL_GAP_THRESHOLD`        | 0.05    | Null-gap rate above which a tier may be considered “leaky”. |
| `DEFAULT_MIN_INCREMENTAL_COVERAGE`  | 0.03    | Minimum incremental coverage to add a tier.                 |
| `DEFAULT_MAX_TIERS`                 | 3       | Cap on cascade depth.                                       |
| `DEFAULT_MIN_CONFIDENCE`            | 0.35    | Floor for tier eligibility.                                 |
| `DEFAULT_MIN_GAP_COVERAGE`          | 0.15    | Gap coverage heuristic threshold.                           |
| `DEFAULT_FALLBACK_POOL_SIZE`        | 12      | Pool size for ranked fallbacks.                             |
| `DEFAULT_SYNTHESIZED_POOL_SIZE`     | 5       | Pool for synthesized gap fallbacks.                         |
| `SEVERE_EXPLOSION_REJECT_THRESHOLD` | 5.0     | Reject tiers with extreme join explosion.                   |
| `DEFAULT_MATERIAL_SIDE_RATE`        | 0.03    | Materiality on a side for gap logic.                        |


### Tier ladder (typical)

1. **Tier 1 (`role=primary`)** — Highest-confidence `[ScoredJoinKeyCandidate](models.py)`, often `source=ranked_candidate`. May use `match_mode="substring"` when the scorer chose substring matching.
2. **Tier 2+ (`role=fallback`)** — Additional keys that improve **incremental** coverage on rows not matched or gated by nulls; may include `source=synthesized_gap_fallback` (composite/synthesized pairings for gap fill).

`[CascadedJoinTier](models.py)` exposes `incremental_coverage_rate_df1/df2`, `null_gap_rate_*`, `cumulative_coverage_rate_*`, `warnings`, etc., for downstream UX.

### Synthesized gap fallbacks — measure column hedge

When building **`synthesized_gap_fallback`** candidates, `[_synthesize_gap_fallback_candidates](cascade.py)` seeds column pools from ranked singles, **`_top_gap_columns`** (per side), and a small fixed add-on: **`_top_gap_measure_columns(..., limit=3)`** on **each** DataFrame’s gap subset. That hedge keeps **measure-like** columns in the synthesis grid even when **identifiers** dominate gap heuristics, so **(temporal, measure)** composites (e.g. **date + amount**) can still be formed for tier-2 gap fill. **Ranked top-5 join keys** can stay unchanged while **cascade tier count** changes, because this only widens the **synthesized** pool.

---

## Worked examples (synthetic)

### A — Signal-only sum (`score_pair`)

Using two hand-built `[ColumnProfile](models.py)`s and short series (see `[TestScoringDocumentationGolden](../../test/test_join_key_scorer.py)`), `[score_pair](signals.py)` yields:


| Signal                     | raw    | weight | weighted       |
| -------------------------- | ------ | ------ | -------------- |
| name_similarity            | 0.4800 | 0.07   | 0.033600       |
| value_overlap_jaccard      | 0.5000 | 0.14   | 0.070000       |
| directional_containment    | 0.6667 | 0.13   | 0.086667       |
| pattern_match              | 1.0000 | 0.10   | 0.100000       |
| cardinality_compatibility  | 1.0000 | 0.08   | 0.080000       |
| entropy_penalty            | 1.0000 | 0.09   | 0.090000       |
| type_compatibility         | 1.0000 | 0.07   | 0.070000       |
| distribution_similarity    | 0.6667 | 0.07   | 0.046667       |
| null_profile_compatibility | 1.0000 | 0.06   | 0.060000       |
| semantic_role_penalty      | 0.9400 | 0.12   | 0.112800       |
| transform_aware_match      | 0.0000 | 0.07   | 0.000000       |
| **Sum**                    |        |        | **≈ 0.749733** |


`substring_containment` is reported with weight **0** (auxiliary).

### B — Large path: profile-only + distribution

For the same profiles, `score_pair_profile_only` ≈ **0.703067** (distribution weight 0.07 excluded). Adding `distribution_similarity` weighted term ≈ **0.046667** gives the same total **≈ 0.749733** as full `score_pair`.

### C — Trial blend

With signal **S = 0.749733** and example `trial_score = 0.65`:

`0.85 * 0.749733 + 0.15 * 0.65` **≈ 0.7348**

If explosion dampening applies (example): multiply by `damp` from the formula in [Explosion dampening](#explosion-dampening-all-top-10-trial-candidates).

### D — Phase 4.4 shape

Log line format (stderr):

`Phase4.4 'Order ID' <-> 'Sale Order Number': pre=... trial_score=... match_rate=... min_side_coverage=... boost=... max_allowed=... post=...`

Interpretation: `capped_boost = min(max_allowed, pre * boost)` with `max_allowed` from coverage; `post = max(pre, capped_boost)` so Phase 4.4 never lowers confidence below `pre`.

### E — Substring escape hatch

If **raw** `substring_containment > 0.5` and **equality** trial join yields `match_rate == 0`, Phase 4 keeps `**confidence = score`** instead of `0.85*score + 0.15*trial_score`, avoiding a false zero from embedded-ID semantics.

---

## Real-dataset narratives

Re-run `score_join_keys` on your copies of the files when verifying; rankings can shift slightly with data or dependency updates.

### F — `Order ID` ↔ `Sale Order Number` (Flipkart OMS vs Unicommerce, test3)

- **Test:** `[test3_order_id_vs_sale_order_number](../../test/test_join_key_scorer.py)` expects this pair within the ranked list with confidence ≥ **0.50**.
- **Behavior:** Often **substring / embedded** relationship: canonical values on one side may appear inside longer strings on the other, so **value overlap** signals and `substring_containment` are high while **equality** `match_rate` can be **0**. Phase 4 applies the [substring escape hatch](#e--substring-escape-hatch); Phase 4.4 can still boost identifier pairs and cap by coverage when `match_rate > 0`.
- **Diagnostics:** `JOIN_KEY_SCORER_LOG_PHASE44=focus` logs only columns named `**Order ID`** and `**Sale Order Number**`.

### G — ERP vs POS (`test6`: `ERP Raw.csv` vs `POS File.csv`)

- **Test:** `[test_expected_key_pair_is_ranked](../../test/test_join_key_scorer.py)` requires `**NET_AMOUNT` ↔ `Amount`** at rank ≤ **10** with confidence ≥ **0.49** (amount reconciliation scenario).
- **Observed ranking tension (example insight run):** A **free-text / reference** pair such as `**COMMENTS` ↔ `RRN`** can appear **above** `**NET_AMOUNT` ↔ `Amount`** on raw scores because trial metrics may look “cleaner” (e.g. **1:1**-like key overlap vs **N:M** amount joins with more unmatched mass). Final scores are still bounded by measure dampening, explosion, and overlap semantics — document the **actual** `signals` + `trial_join_metrics` from `JoinKeyScoringResult` for your file versions rather than assuming a fixed “0.9 → 0.68” unless you capture a before/after trace for that run.

### H — Cascade tiers (`test10`: GSE vs Trinity ledger)

With repo files under `[test10/](../../../test10)` (`GSE _ledger 25-26.csv`, `TRINITY LEDGER 25-26.csv`), a representative run produced:

- **Top candidate:** `Ref` ↔ `Vch No.`, `match_mode=substring`, confidence ≈ **0.506**, relationship often `unknown` until downstream use.
- **Cascade:** **2** tiers; tier 1 `ranked_candidate` substring join; tier 2 `**synthesized_gap_fallback`** (exact key) with lower confidence to cover null/gap rows — see `[test_test10_prefers_embedded_voucher_key_over_amount_pair](../../test/test_join_key_scorer.py)` for asserted structure (`tier2.source`, incremental coverage on df2, etc.).

**Before/after:** A single top join might leave large **null gaps** on one side; the cascade adds a **second tier** aimed at **incremental** coverage on gap-eligible rows (`incremental_coverage_rate_df2` / predicted coverage on `[CascadedJoinStrategy](models.py)`).

### I — Ledger pairs (`test13`): temporal + amount cascade

On repo **`test13/`** ledgers, the **measure hedge** (subsection **Synthesized gap fallbacks — measure column hedge** under [Cascade strategy](#cascade-strategy-build_cascade_strategy)) helps the cascade reach **two tiers** (e.g. document date + credit amount vs date + debit) when identifier-heavy gap pools would otherwise starve synthesized **(temporal, measure)** composites — leaving **one tier** and “no valid fallback” style outcomes. **test10** / **test14** / **test15** can still differ by **null-gap thresholds**, **incremental coverage** rules, and other cascade gates; not every dataset gains an extra tier from this hedge alone.

---

## Regression anchors

- `[app/test/test_join_key_scorer.py](../../test/test_join_key_scorer.py)` — unit tests, prefilter, real dataset parametrized cases, cascade tests, `**TestScoringDocumentationGolden`** (frozen synthetic `score_pair` total), optional **`test_temporal_only_single_column_not_in_top_five_real_ledgers`** (repo `test13`–`test15` CSVs when present).
- `[app/test/test_join_key_real_dataset_report.py](../../test/test_join_key_real_dataset_report.py)` — optional reporting over datasets when files exist.
- `[scripts/join_key_cascade_change_compare.py](../../../scripts/join_key_cascade_change_compare.py)` — optional script to compare cascade tier counts / top-5 **before vs after** local changes (e.g. toggling the measure hedge path for comparison).

---

## File map


| Topic         | Module                           |
| ------------- | -------------------------------- |
| Profiling     | `[profiler.py](profiler.py)`     |
| Orchestration | `[scorer.py](scorer.py)`         |
| Signals       | `[signals.py](signals.py)`       |
| Trial join    | `[trial_join.py](trial_join.py)` |
| Prefilter     | `[prefilter.py](prefilter.py)`   |
| Composites    | `[composite.py](composite.py)`   |
| Cascade       | `[cascade.py](cascade.py)`       |
| Types         | `[models.py](models.py)`         |


