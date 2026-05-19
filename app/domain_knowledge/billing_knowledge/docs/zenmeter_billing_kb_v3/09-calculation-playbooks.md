---
title: Calculation Playbooks
doc_type: calculation_playbook
domain: calculation
related_domains: [charge, pricing, tiered_pricing, retrospective, fx, waiver, credit_note, invoice, troubleshooting]
keywords: [estimate charge, calculate charge, missing fields, required fields, tiered calculation, slab calculation, unit charge estimate, percentage charge estimate, flat charge estimate, retrospective calculation, FX conversion, min max cap]
---

# Calculation Playbooks

Use this page when a user asks the assistant to calculate, estimate, validate, or debug a billing amount.

This page is not a replacement for live platform calculation. It helps the assistant reason from the user's supplied numbers and explain what additional fields are needed. Final billing can still differ because of uploaded source data, conditions, approval state, FX setup, waivers, caps, invoice grouping, hierarchy rollup, and live platform configuration.

## How The Assistant Should Handle Calculation Questions

When the user asks for a calculation, the assistant should follow this order:

1. Identify the pricing or correction type.
2. Extract the numbers and configuration details already provided by the user.
3. Check whether the minimum required fields are present.
4. If required fields are missing, ask focused follow-up questions instead of guessing.
5. If enough fields are present, calculate an estimate and show the formula.
6. State assumptions clearly.
7. Mention what can make the platform result different from the estimate.

The assistant should avoid saying an amount is final unless the retrieved platform data confirms the exact charge configuration, source data, FX rate, waiver, cap, and approval/invoice state.

## Calculation Logic Notes

For user-facing estimates, show the base charge first and then show modifiers separately. This makes it easier to explain why the platform amount may differ.

Use this reasoning order:

1. Determine eligible source quantity or amount after conditions.
2. Apply the pricing formula for the charge type.
3. Apply charge-level escalation if the user provides it.
4. Show min/max feature or max charge cap effect separately if provided.
5. Show FX conversion separately if charge and billing currencies differ.
6. Show waiver or credit note impact separately because these are correction or invoice-impact concepts, not always part of the base charge formula.

Platform calculators commonly round calculated charge amounts to decimal precision after formula calculation. For estimates, round sensibly and state if exact platform rounding is not confirmed.

## Universal Inputs That Can Change A Calculation

Almost every charge estimate can change based on these inputs.

| Input | Why it matters |
|---|---|
| Pricing type | Determines the formula and required fields. |
| Billing period | Determines which source records, cadence window, FX rate, and tier cycle apply. |
| Customer or billed hierarchy | Determines rollup, invoice owner, customer-specific FX, and customer-level caps. |
| Charge currency | Currency in which the charge is calculated first. |
| Billing currency | Currency expected on invoice/reporting output. |
| Source quantity or amount | The base value used by unit, percentage, tiered, range, selective, and retrospective logic. |
| Conditions | Decide which records are included or excluded. |
| File schema and source attribute | Decide which uploaded field is counted, summed, or evaluated. |
| Cadence and calculation point | Decide when a recurring charge is calculated. |
| Min or max feature | Can lift or cap the calculated amount after the base formula. |
| Max charge config | Can cap consumption at customer or charge level for a period. |
| Waiver | Can reduce invoice amount after charge calculation. |
| Credit note | Can create a separate negative adjustment after billing review. |
| FX rate | Can change converted amount and tier/slab evaluation when currencies differ. |

## Standard Estimate Response Shape

When enough data is present, answer in this shape:

```text
Based on the details provided, I can estimate it as follows.

Inputs used:
- Pricing type:
- Quantity or amount:
- Rate or tiers:
- Currency:
- Period:

Calculation:
- Step 1:
- Step 2:
- Estimated charge:

Assumptions:
- ...

Could differ in the platform if:
- conditions exclude some records
- FX, cap, waiver, or approval state applies
- tier cycle already has prior consumption
```

When enough data is not present, answer in this shape:

```text
I need these fields before I can estimate this safely:
1. ...
2. ...
3. ...

Optional but useful:
- ...
```

## Flat Charge Estimate

Use when the customer pays a fixed amount for a period, event, or configured occurrence.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Flat amount | Yes | Fixed charge amount. |
| Currency | Yes | Currency of the charge. |
| Billing period or occurrence | Required for recurring questions | Period where the fixed amount applies. |
| Recurrence/cadence | Required for recurring questions | Whether the flat amount is one-time or repeats. |

### Optional Modifiers

| Modifier | Effect |
|---|---|
| Conditions | A flat charge may still depend on eligible records if configured with file-backed rules. |
| Min/max feature | Can lift or cap the amount. |
| Max charge config | Can cap what is consumed in a period. |
| FX | Converts charge currency to billing currency. |
| Waiver | Reduces invoice amount after charge calculation. |

### Formula

```text
Estimated charge = configured flat amount
```

If recurring:

```text
Estimated total across periods = flat amount x number of eligible occurrences
```

### Ask If Missing

- "What is the configured flat amount and currency?"
- "Is this one-time or recurring?"
- "Which billing period or how many occurrences should I estimate?"
- "Is there any waiver, cap, or FX conversion to apply?"

### Example

```text
Monthly platform fee: INR 50,000
Period requested: April to June 2026

Estimated total = 50,000 x 3 = INR 150,000

Assumptions:
The charge is active for all three months.
No waiver, cap, FX conversion, or rejected approval state applies.
```

## Unit Amount Charge Estimate

Use when the customer pays a fixed rate per unit, record, event, transaction, or quantity.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Billable quantity | Yes | Count or quantity to multiply. |
| Unit amount/rate | Yes | Amount charged per unit. |
| Currency | Yes | Currency of the charge. |
| Source report or file schema | Required for file-driven charges | Determines which uploaded fields can be selected. |
| Aggregation mode | Required for file-driven charges | `Sum` aggregates the expression result; `Count` counts eligible records. |
| Attribute source or formula | Required for file-driven charges | Defines the base value before multiplying by the unit amount. |
| Conditions | Required when only some records count | Filters that decide eligible quantity. |
| Billing period | Required for operational estimate | Period used to count records. |

### Optional Modifiers

| Modifier | Effect |
|---|---|
| Source attribute | Determines which uploaded field is counted. |
| File schema | Determines whether the source attribute is available. |
| Charge-level escalation | Can change the unit rate before multiplication. |
| Min/max feature | Can lift or cap the result. |
| Max charge config | Can cap charge consumption in the active period. |
| FX | Converts the final amount. |
| Waiver | Reduces invoice amount after calculation. |

### Formula

```text
Estimated charge = eligible quantity x unit amount
```

For UI-configured file-driven unit charges:

```text
Billable base value = Sum or Count of selected source expression after conditions
Estimated charge = billable base value x unit amount
```

### Ask If Missing

- "What is the billable quantity or count?"
- "What is the unit rate and currency?"
- "Which report/file schema and attribute source should be used?"
- "Is the source aggregated by Sum or Count?"
- "Is there a formula, and what is the complete expression?"
- "Should all records count, or only records matching conditions such as status = SUCCESS?"
- "Which billing period are we estimating?"
- "Should I apply any cap, waiver, escalation, or FX conversion?"

### Example

```text
Scenario:
Uploaded rows for March 2026: 18,500
Condition: transaction_status = SUCCESS and payment_method = UPI
Rows matching condition: 14,200
Unit rate: INR 2.75
Minimum commitment: INR 35,000
Approved waiver: INR 2,000

Base charge = 14,200 x 2.75 = INR 39,050
Minimum check = max(39,050, 35,000) = INR 39,050
Waiver impact = 39,050 - 2,000 = INR 37,050

Estimated invoice impact = INR 37,050

Assumptions:
The 14,200 count is already filtered for all billing conditions.
No max charge cap or FX conversion applies.
```

If the user only says "I had 12,000 transactions", ask whether all 12,000 are billable or whether conditions such as successful status, payment method, merchant, product, or transaction type should filter the count.

### Example: UI Formula With Optional Controls

```text
Pricing type: Fixed Unit Based
Aggregation: Sum
Source report: Daily CLP Transaction Report
Formula: activation_count - cancel_activation_count
Unit amount: INR 2
Discount: 8%
Minimum commitment: INR 30,000

activation_count = 18,000
cancel_activation_count = 500
Billable base value = 18,000 - 500 = 17,500
Base charge = 17,500 x 2 = INR 35,000
Discount = 35,000 x 8% = INR 2,800
After discount = INR 32,200
Minimum commitment check = max(32,200, 30,000) = INR 32,200

Estimated charge = INR 32,200
```

If a max amount is present, cap the result after explaining the base calculation and any discount or commitment assumptions separately. For charge-level max amount, ask for max amount, currency, frequency, and starting date. If an active partner-level max amount already exists for the same partner/customer, the platform can reject charge-level max amount creation.

## Percentage Charge Estimate

Use when a percentage is applied to a selected amount or value.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Base amount | Yes | Amount on which percentage is applied. |
| Percentage rate | Yes | Rate between 0 and 100. |
| Currency | Yes | Currency of the base and output. |
| Source report or file schema | Required for file-driven charges | Determines which uploaded fields can be selected. |
| Source attribute | Required for uploaded-data questions | Field that provides the amount, such as transaction amount. |
| Formula | Required when the base is derived | Expression that creates the eligible base amount before applying the percentage. |
| Aggregation mode | Required for file-driven charges | Usually `Sum` for amount fields. |
| Conditions | Required when only some records count | Filters that decide eligible amount. |

### Optional Modifiers

| Modifier | Effect |
|---|---|
| Aggregation rule | Base amount may be a sum of eligible records, not a single number. |
| Charge-level escalation | Can change the percentage before calculation. |
| Min/max feature | Can lift or cap the calculated amount. |
| Max charge config | Can cap period consumption. |
| FX | Converts the result. |
| Waiver | Reduces invoice amount after calculation. |

### Formula

```text
Estimated charge = eligible base amount x percentage / 100
```

For UI-configured file-driven percentage charges:

```text
Eligible base amount = Sum of selected amount expression after conditions
Estimated charge = eligible base amount x percentage / 100
```

### Ask If Missing

- "What amount should the percentage be applied to?"
- "What is the percentage rate?"
- "Which report/file schema and amount attributes should be used?"
- "Is there a formula for the base amount?"
- "Is the amount already filtered for eligible records?"
- "What is the currency?"
- "Should any cap, waiver, escalation, or FX conversion apply?"

### Example

```text
Scenario:
Gross transaction value: INR 25,00,000
Condition: transaction_status = SUCCESS
Eligible successful value: INR 18,40,000
Configured percentage: 1.8%
Charge-level escalation for the period: +10% on the rate
Maximum feature: INR 35,000

Effective percentage = 1.8% x 1.10 = 1.98%
Base charge = 18,40,000 x 1.98 / 100 = INR 36,432
Maximum check = min(36,432, 35,000) = INR 35,000

Estimated charge = INR 35,000

Assumptions:
The eligible value is already filtered from uploaded source data.
No waiver, credit note, or FX conversion applies.
```

If the user provides gross transaction value but not eligibility conditions, explain that the platform may calculate on a smaller eligible amount after filtering.

### Example: UI Formula

```text
Pricing type: Fixed Percentage
Aggregation: Sum
Source report: Daily CLP Transaction Report
Formula: activation_amount - cancel_activation_amount
Percentage: 1.75%

activation_amount = INR 12,50,000
cancel_activation_amount = INR 50,000
Eligible base amount = 12,50,000 - 50,000 = INR 12,00,000
Calculated charge = 12,00,000 x 1.75 / 100 = INR 21,000

Estimated charge = INR 21,000
```

For percentage charges, prefer amount fields such as activation amount, transaction amount, gross value, net value, or processed value. Do not use count fields unless the contract clearly defines the base as a count-derived value.

## Range Charge Estimate

Use when a single range or band is selected based on where the amount falls. This is different from progressive tiering because only the matched range is applied.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Evaluation amount | Yes | Amount or quantity used to find the matching range. |
| Range boundaries | Yes | Minimum and maximum for each range. |
| Charge type per range | Yes | Flat, percentage, or unit price. |
| Rate or amount for matched range | Yes | Value applied after range is selected. |
| Currency | Yes | Currency of the charge. |

### Optional Modifiers

| Modifier | Effect |
|---|---|
| Open-ended final range | Last range may have no maximum. |
| Charge-level escalation | Can change the matched range rate or amount. |
| Min/max feature | Can lift or cap final amount. |
| FX | Converts the result. |

### Formula

First find the range where the evaluation amount fits.

Then apply the matched range:

```text
Flat range: estimated charge = flat amount
Percentage range: estimated charge = evaluation amount x percentage / 100
Unit price range: estimated charge = evaluation amount x unit price
```

### Ask If Missing

- "What amount or quantity should be evaluated?"
- "What are the range boundaries?"
- "For the matched range, is the charge flat, percentage, or unit based?"
- "What currency should the estimate use?"

### Example

```text
Scenario:
Monthly processed value: INR 12,40,000
Range charge uses the processed value to select one band.
Ranges:
0 - 5,00,000: flat INR 8,000
5,00,001 - 10,00,000: 1.25% of processed value
10,00,001 and above: 1.10% of processed value

Matched range: 10,00,001 and above
Base charge = 12,40,000 x 1.10 / 100 = INR 13,640

Estimated charge = INR 13,640

Why this is not progressive tiering:
Only the matched range applies. The lower bands are not separately charged.
```

### Flat/Volume Tiered Flat Pricing Example

```text
Pricing type: Flat/Volume Tiered
Range charge is based on: Flat Pricing
Currency: INR
Use attribute source as: Sum
Evaluated amount for May 2026: 8,500

Range:
0 - 10,000: flat INR 5,000

Matched range: 0 - 10,000
Estimated charge = INR 5,000
```

If the user expects slab behavior, clarify that this is not progressive slab pricing. The full evaluated amount selects one range, and the charge comes from that matched range.

## Tiered Charge Estimate

Use when pricing changes as cumulative volume or value crosses thresholds.

Tiered questions are easy to miscalculate because users may mean different commercial patterns. Before estimating, confirm whether the setup is progressive/slab-style or all-volume/band-style.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Tiering behavior | Yes | Progressive/slab, cumulative tier progression, or all-volume/band-style. |
| Quantity or amount | Yes | Volume/value being evaluated. |
| Tier boundaries | Yes | Minimum and maximum for each tier. |
| Tier charge type | Yes | Unit price, percentage, or flat amount. |
| Tier rates or amounts | Yes | Values applied inside each tier. |
| Currency | Yes | Charge currency. |
| Billing period or cycle | Required for platform-like estimate | Determines reset window and prior consumption. |

### UI Fields To Ask For

When the user is asking about a platform-configured progressive tiered charge, ask for these fields if not already provided.

| UI field | Why it matters |
|---|---|
| Pricing Type | Confirms whether the setup is `Progressive Tiered (Slab)` or another tier/range style. |
| Hierarchy at which pricing is applied | Determines whose prior usage is accumulated for slab progression. |
| Reset Frequency and start date | Determines the active tier cycle and whether prior consumption should reset. |
| Choose existing tiered prices or define custom tiering | Tells whether the tiers are reused from an existing config or entered in this charge. |
| Tiering basis | Determines whether slab values are unit price, percentage, or flat pricing. |
| From / To / rate rows | Defines slab boundaries and rates. |
| Slab currency | Determines whether thresholds are evaluated in a different currency. |
| Use attribute source as | Determines whether source rows are counted or numeric values are summed. |
| Source report and attribute source | Identifies the uploaded data field used as the base usage/value. |
| Conditions | Determines which records are included before tiering. |

### Optional But Often Important

| Modifier | Effect |
|---|---|
| Prior cycle consumption | Determines where the current calculation starts in cumulative tier progression. |
| Reset frequency | Determines when tier accumulation resets. |
| Grouping hierarchy level | Determines whose cumulative usage is measured. |
| Slab currency | May require conversion before tier thresholds are evaluated. |
| FX rate | Can affect threshold evaluation and final charge. |
| Charge-level escalation | Can change tier rates before calculation. |
| Min/max feature | Can lift or cap the final charge. |
| Max charge config | Can cap period consumption. |

### Ask If Missing

- "Is this progressive/slab pricing where each tier applies only to the portion inside that slab, or all-volume pricing where one tier rate applies to the whole quantity?"
- "What quantity or amount should be evaluated?"
- "What are the tier boundaries and rates?"
- "Is there prior usage in the same billing cycle?"
- "What is the reset frequency and billing period?"
- "Is there a different slab currency or FX conversion?"

## Progressive Or Slab Tiered Estimate

Use when each tier applies only to the portion of volume/value that falls inside that tier.

### Formula

```text
Estimated charge =
  portion in tier 1 x tier 1 rate
+ portion in tier 2 x tier 2 rate
+ portion in tier 3 x tier 3 rate
...
```

For percentage tiers:

```text
Tier charge = tier portion x percentage / 100
```

For flat tiers:

```text
Tier charge = flat amount for the applicable tier event or tier step
```

### Example

```text
Scenario:
Current file has 25,000 eligible transactions.
The monthly tier cycle already consumed 8,000 transactions before this file.
Tier 1: 0 - 10,000 at INR 2 per transaction
Tier 2: 10,001 - 20,000 at INR 1.5 per transaction
Tier 3: 20,001 and above at INR 1 per transaction
Monthly max charge remaining: INR 35,000

Start position: 8,000 prior consumption
Current file quantity: 25,000

Tier 1 remaining capacity:
10,000 - 8,000 = 2,000
Tier 1 charge = 2,000 x 2 = INR 4,000

Tier 2 consumed by this file:
10,000
Tier 2 charge = 10,000 x 1.5 = INR 15,000

Tier 3 consumed by this file:
25,000 - 2,000 - 10,000 = 13,000
Tier 3 charge = 13,000 x 1 = INR 13,000

Base tiered charge = 4,000 + 15,000 + 13,000 = INR 32,000
Max charge cap check = min(32,000, 35,000 remaining) = INR 32,000

Estimated charge after cap = INR 32,000

Assumptions:
The cycle's prior consumption is correct.
No FX conversion, waiver, or rejected approval state applies.
```

### Platform-Like Cumulative Tier Behavior

If the billing cycle already has prior consumption, the new amount may start from the current accumulated position rather than from zero.

If prior cycle consumption is unknown, say the estimate assumes the cycle starts at zero.

## All-Volume Or Band-Style Tier Estimate

Use when the overall quantity selects one tier, and that tier's rate applies to the whole quantity. Some users call this volume tiered pricing. If the platform setup actually uses range charge or another tier strategy, use that setup instead.

### Formula

```text
Find tier containing total quantity.
Estimated charge = full quantity x matched tier rate
```

For a flat band:

```text
Estimated charge = matched tier flat amount
```

### Example

```text
Scenario:
Total monthly quantity: 18,000 transactions
Tier 1: 0 - 10,000 at INR 3
Tier 2: 10,001 - 50,000 at INR 2.5
Tier 3: 50,001 and above at INR 2

Matched tier: Tier 2
All-volume estimate = 18,000 x 2.5 = INR 45,000

If the same numbers were progressive:
10,000 x 3 = INR 30,000
8,000 x 2.5 = INR 20,000
Progressive estimate = INR 50,000

Difference:
All-volume applies one matched rate to the full quantity.
Progressive/slab applies each rate only to the portion inside that slab.
```

### Important Difference

Using 12,000 transactions with tiers `0 - 10,000 at INR 3` and `10,001 - 50,000 at INR 2.5`:

```text
Progressive estimate: INR 35,000
All-volume estimate: INR 30,000
```

If the user does not specify the tiering behavior, ask before estimating.

## Selective Charge Estimate

Use when multiple charge options are calculated and the platform selects either the maximum or minimum result.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Selection method | Yes | Maximum or minimum. |
| Charge options | Yes | Candidate flat or percentage calculations. |
| Base amount | Required for percentage options | Amount used by percentage options. |
| Charge values | Yes | Flat amount or percentage for each option. |
| Currency | Yes | Currency of estimate. |

### Optional Modifiers

| Modifier | Effect |
|---|---|
| Evaluation attribute | Percentage option may use a specific amount attribute. |
| Attribute adjustments | Additional attributes may be added or subtracted before percentage calculation. |
| Conditions | Decide which records are evaluated. |
| Min/max feature | Can lift or cap selected result. |

### Formula

Calculate each option first.

```text
Flat option = configured flat amount
Percentage option = adjusted base amount x percentage / 100
```

Then select:

```text
MAXIMUM: final charge = highest option result
MINIMUM: final charge = lowest option result
```

### Ask If Missing

- "Should the platform choose the maximum or minimum result?"
- "What are the charge options?"
- "For percentage options, what base amount or evaluation attribute should be used?"
- "Should any attributes be added or subtracted before calculating?"

### Example

```text
Selection method: MAXIMUM
Base amount: INR 80,000
Adjustment attributes:
delivery_fee = INR 2,000 added
refund_amount = INR 5,000 subtracted

Option 1: flat INR 1,500
Option 2: 2% of adjusted amount

Adjusted amount = 80,000 + 2,000 - 5,000 = INR 77,000
Option 1 result = INR 1,500
Option 2 result = 77,000 x 2 / 100 = INR 1,540

Selected result under MAXIMUM = INR 1,540

If selection method were MINIMUM, selected result would be INR 1,500.
```

## Expression Or Composite Charge Estimate

Use when a final amount is built from variables, constants, dependent charges, or a formula.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Expression formula | Yes | Mathematical formula to evaluate. |
| Variable values | Yes | Values for every variable used in the formula. |
| Variable source | Required for platform setup explanation | Attribute, surcharge/dependent charge, or constant. |
| Currency | Yes | Currency of the result or source amounts. |

### Optional Modifiers

| Modifier | Effect |
|---|---|
| Dependent charge status | A referenced child charge must exist and calculate correctly. |
| SUM operator | Referenced charge values may need aggregation. |
| Sub-calculation | Expression result may feed percentage, unit, or tiered calculation. |
| Cadence compatibility | Parent and child charge timing must be compatible. |
| FX | Needed when variables or dependent charges use different currencies. |
| Min/max feature | Can lift or cap final result. |

### Formula

```text
Estimated charge = evaluated expression result
```

If sub-calculation exists:

```text
Estimated charge = sub-calculation(expression result)
```

### Ask If Missing

- "What is the expression formula?"
- "What are the values for each variable?"
- "Are variables constants, uploaded attributes, or dependent charges?"
- "Should any referenced child charges be summed?"
- "What is the cadence of the composite charge and the cadence of each referenced child charge?"
- "Is there a sub-calculation such as percentage, unit, or tiered logic after the expression?"

### Example

```text
Expression:
(base_fee + SUM(success_txn_fee) - promo_credit) * tax_factor

Values:
base_fee = INR 50,000
success_txn_fee child charges:
  File 1 = INR 18,000
  File 2 = INR 22,000
promo_credit = INR 5,000
tax_factor = 1.18

SUM(success_txn_fee) = 18,000 + 22,000 = INR 40,000
Expression base = 50,000 + 40,000 - 5,000 = INR 85,000
Expression result = 85,000 x 1.18 = INR 1,00,300

Estimated composite charge = INR 1,00,300

Assumptions:
Both child charges are calculated for the same intended period.
No child charge is excluded unexpectedly from final billing.
All variables use the same currency.
```

### When Not To Estimate

Do not estimate a composite charge from only the parent name. Ask for the expression and variable values. If variables are dependent charges, ask whether those child charges are already calculated and approved.

## Pending Input Or Adhoc Charge Estimate

Use when the platform is waiting for a user-provided amount.

This playbook is for `Adhoc` / `Pending Input Charge`, not for `+ Add Manual Charge`.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| User-provided amount | Yes | Final amount entered by user or finance. |
| Currency | Yes | Currency of the entered amount. |
| Billing period | Usually yes | Period where the amount applies. |
| Reason or business context | Recommended | Helps approval and audit. |

### Formula

```text
Estimated charge = user-provided amount
```

If the amount is corrected through reprocess reject:

```text
Final estimated charge = corrected user-provided amount
```

### Ask If Missing

- "What amount should be entered?"
- "What currency should it use?"
- "Which billing period does it belong to?"
- "What reason should approvers see?"

### Example

```text
Implementation support fee entered by user: INR 25,000
Billing period: March 2026
Reason: Additional support hours approved in customer ticket CS-1042

Estimated charge = INR 25,000
```

If no amount is provided, explain that this charge cannot be calculated automatically and remains pending until input is supplied.

### Correction And Bulk Invoice Example

```text
Charge: ACME Adhoc Support Fee
Billing period: May 2026
Initial amount entered: INR 180
Reviewer asks for correction through Reprocess Reject: update amount to INR 240
Corrected amount entered: INR 240

Final adhoc charge = INR 240

Approved credit note selected in same invoice run = INR -200
Bulk invoice total = 240 - 200 = INR 40
```

Use this pattern when a user asks why the pending charge came back after reprocess reject or why the invoice total is lower than the adhoc amount.

### Manual Charge Difference

For manual charge questions, use the entered amount as the starting amount, then check approval, partner-level cap, waiver, FX, and invoice status.

## Retrospective Charge Estimate

Use when historical activity must be recalculated or corrected using tier-like retrospective logic.

Retrospective charging is different from normal tiering. It can calculate what the historical charge should have been at the current cumulative tier, then subtract what was already charged in the cycle.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Historical period | Yes | Period being corrected. |
| New activity amount or quantity | Yes | Current transaction/file amount being applied. |
| Prior cumulative amount | Yes for useful estimate | Existing cycle accumulation before this correction. |
| Previously charged amount | Yes for retrospective delta | Amount already charged in the cycle. |
| Pricing tiers | Yes | Retrospective tier boundaries and rates. |
| Charge type | Yes | Unit price, percentage, or flat. |
| Currency | Yes | Charge currency. |

### Optional Modifiers

| Modifier | Effect |
|---|---|
| Processing cycle | Determines which historical accumulation is used. |
| Grouping hierarchy level | Determines whose historical usage is evaluated. |
| Slab currency and FX | Can affect threshold evaluation and correction amount. |
| Max charge config | Can cap correction consumption. |
| Credit note or waiver | May be more appropriate if the correction is a simple downward adjustment. |

### Formula

```text
Cumulative amount = prior cumulative amount + new amount
Find current tier from cumulative amount.
Total charge at current tier = cumulative amount evaluated using current tier rate or amount.
Retrospective charge = total charge at current tier - previously charged amount
```

For unit price:

```text
Total charge at current tier = cumulative amount x current tier unit price
```

For percentage:

```text
Total charge at current tier = cumulative amount x current tier percentage / 100
```

For flat:

```text
Total charge at current tier = current tier flat amount
```

### Ask If Missing

- "Which historical period are we correcting?"
- "What is the prior cumulative volume or amount?"
- "What new amount or quantity should be applied?"
- "How much was already charged in that cycle?"
- "What are the retrospective tiers and charge type?"
- "Is this intended as recalculation, credit note, or waiver?"

### Example: Unit Price Retrospective

```text
Scenario:
April 2026 usage was originally charged before the customer crossed the next tier.
Prior cumulative volume in the cycle: 1,000 units
New backdated volume discovered: 500 units
Cumulative volume after correction: 1,500 units

Tiers:
0 - 1,000: INR 5 per unit
1,001 - 5,000: INR 4 per unit

Previously charged: 1,000 x 5 = INR 5,000
Total charge at current tier: 1,500 x 4 = INR 6,000

Retrospective charge = 6,000 - 5,000 = INR 1,000

Interpretation:
The correction is not 500 x 4 = INR 2,000.
It recalculates the cumulative amount at the current retrospective tier and subtracts what was already charged.
```

### Example: Percentage Retrospective

```text
Prior cumulative value: INR 10,000
New value: INR 5,000
Cumulative value: INR 15,000

Tiers:
0 - 10,000: 2.5%
10,001 - 50,000: 2.0%

Previously charged: INR 250
Total charge at current tier: 15,000 x 2 / 100 = INR 300

Retrospective charge = 300 - 250 = INR 50
```

If the user only wants a simple downward correction after invoicing, suggest evaluating credit note instead of retrospective recalculation.

## Min Or Max Feature Estimate

Use when a charge has a lower or upper boundary applied after base calculation.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Base calculated amount | Yes | Amount before boundary. |
| Min or max type | Yes | Whether to apply floor or cap. |
| Boundary value | Yes | Minimum or maximum allowed amount. |
| Currency | Yes | Currency of base and boundary. |

### Formula

For minimum:

```text
Final amount = max(base calculated amount, minimum value)
```

For maximum:

```text
Final amount = min(base calculated amount, maximum value)
```

### Example

```text
Scenario:
Eligible value: INR 4,00,000
Percentage: 1.5%
Minimum commitment: INR 10,000
Maximum feature: INR 25,000

Base calculated charge = 4,00,000 x 1.5 / 100 = INR 6,000
Minimum check = max(6,000, 10,000) = INR 10,000
Maximum check = min(10,000, 25,000) = INR 10,000

Final estimated charge = INR 10,000

If base calculated charge were INR 30,000 instead:
Minimum check would not change it.
Maximum check would cap it to INR 25,000.
```

## Max Charge Config Estimate

Use when there is a period-level cap at customer/partner level or charge level.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Calculated amount before cap | Yes | Amount produced by pricing logic. |
| Max amount | Yes | Cap configured for the period. |
| Remaining cap amount | Yes for accurate estimate | Unused cap amount before this charge. |
| Level type | Yes | Customer/partner level or specific charge level. |
| Period | Yes | Cap period where consumption is tracked. |
| Currency | Yes | Cap currency. |

### Formula

```text
Allowed amount = min(calculated amount before cap, remaining cap amount)
Blocked or capped amount = calculated amount before cap - allowed amount
```

### Example

```text
Scenario:
Charge-level monthly max amount: INR 1,00,000
Already consumed this month: INR 55,000
New calculated charge before cap: INR 60,000

Remaining cap = 1,00,000 - 55,000 = INR 45,000
Allowed amount = min(60,000, 45,000) = INR 45,000
Capped amount = 60,000 - 45,000 = INR 15,000

Estimated charge after max charge config = INR 45,000

Assumption:
The cap currency and charge currency are both INR. If not, FX can affect cap comparison.
```

If the user does not know remaining cap consumption, ask for it or state that the estimate assumes no previous consumption in the cap period.

## FX Conversion Estimate

Use when charge currency and billing/invoice currency differ.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Source amount | Yes | Amount before conversion. |
| From currency | Yes | Currency of source amount. |
| To currency | Yes | Target billing or invoice currency. |
| FX rate | Yes for estimate | Conversion rate. |
| Effective period | Recommended | Period that controls the rate. |

### Optional Modifiers

| Modifier | Effect |
|---|---|
| Customer-specific override | Can take precedence over default rate. |
| Hierarchy rollup | Billed parent may determine override behavior. |
| Slab currency | Tier threshold evaluation may convert before final charge. |

### Formula

```text
Converted amount = source amount x FX rate
```

If using reverse rate:

```text
Converted amount = source amount / reverse FX rate
```

### Ask If Missing

- "What currency is the charge calculated in?"
- "What currency should the invoice/report show?"
- "What FX rate and effective period should I use?"
- "Is there a customer-specific FX override?"

### Example

```text
Scenario:
Charge amount: USD 1,250
Billing currency: INR
Default USD -> INR rate: 82.50
Customer-specific override rate for billed parent: 83.10

Because customer-specific override applies:
Converted amount = 1,250 x 83.10 = INR 1,03,875

If the default rate were used instead:
1,250 x 82.50 = INR 1,03,125

Difference caused by override = INR 750
```

## Waiver Impact Estimate

Use when the user asks what the invoice amount becomes after a waiver.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Charge or invoice subtotal | Yes | Amount before waiver. |
| Waiver amount | Yes | Reduction amount. |
| Currency | Yes | Currency of both amounts. |

### Formula

```text
Estimated amount after waiver = subtotal - waiver amount
```

### Example

```text
Scenario:
Approved charges selected into invoice:
Platform Fee = INR 50,000
Successful Transaction Fee = INR 39,050
Subtotal = INR 89,050

Approved waiver: INR 5,000

Estimated invoice amount after waiver = 89,050 - 5,000 = INR 84,050
```

If waiver approval is pending, explain that the final invoice state may not reflect the waiver until approval is complete.

## Credit Note Impact Estimate

Use when the user asks how a credit note changes net billing interpretation.

### Required Fields

| Field | Required? | Meaning |
|---|---|---|
| Original billed or charge amount | Useful | Amount being corrected. |
| Credit note amount | Yes | Positive reduction amount entered on the credit note form. |
| Currency | Yes | Currency of the credit note. |
| Source reference | Recommended | Invoice, charge, or business reference. |

### Formula

```text
Net impact = original amount - credit note amount
```

### Example

```text
Original invoice amount: INR 89,050
Credit note amount entered: INR 200
Reason: duplicate transaction billing correction

Credit note calculated charge impact = -INR 200
Net commercial impact = 89,050 - 200 = INR 88,850

Important:
The original invoice remains visible for audit.
The credit note creates a separate negative adjustment after approval.
```

Important: A credit note is usually a separate controlled adjustment, not an edit to the original invoice line. In the UI, the credit note amount is entered as a positive number, but the generated Billing Calculations row is shown as a negative credit-note charge.

## When To Ask Follow-Up Instead Of Calculating

Ask follow-up questions instead of calculating when:

- Pricing type is unknown.
- Tiering behavior is unknown.
- Quantity or base amount is missing.
- Rate, percentage, or tier table is missing.
- Currency is missing and FX might matter.
- The user asks for an exact platform result but only provides partial details.
- The calculation depends on source-file conditions that are not provided.
- The calculation depends on prior tier consumption, cap consumption, or approval state.

Good follow-up questions are narrow:

```text
I can estimate this, but I need two details:
1. Is the tiering progressive/slab or all-volume?
2. What are the tier thresholds and rates?
```

Avoid broad follow-ups like:

```text
Please provide all details.
```

## Calculation Differences Users Commonly Miss

| User assumption | What may actually change the amount |
|---|---|
| "All uploaded rows are billable." | Conditions may include only successful, settled, or selected records. |
| "Tier calculation starts from zero." | The cycle may already have prior consumption. |
| "Tiered and range pricing are the same." | Range picks one band; progressive tiering splits volume across slabs. |
| "Charge currency and invoice currency are the same." | FX may convert the amount. |
| "Customer-specific FX is optional." | If configured for the billed hierarchy, it may override the default rate path. |
| "Waiver changes the charge." | Waiver usually reduces invoice/billing output after charge calculation. |
| "Credit note edits the invoice." | Credit note is usually a separate negative adjustment. |
| "Approval does not affect calculation." | Pending or rejected items may not be eligible for invoice generation. |
| "The child customer controls everything." | Billing may roll up to a parent entity for invoice and FX context. |

## Quick Decision Guide

| User asks... | Use playbook |
|---|---|
| "What will this fixed monthly fee be?" | Flat Charge Estimate |
| "I have 12,000 transactions at INR 3 each." | Unit Amount Charge Estimate |
| "Calculate 2% of my successful transaction value." | Percentage Charge Estimate |
| "Amount falls into a band; what is the fee?" | Range Charge Estimate |
| "Calculate slab pricing." | Progressive Or Slab Tiered Estimate |
| "One rate applies after I cross a threshold." | All-Volume Or Band-Style Tier Estimate |
| "Pick higher/lower of two charge options." | Selective Charge Estimate |
| "Base fee plus usage fee minus credit." | Expression Or Composite Charge Estimate |
| "This is adhoc; user will enter amount." | Pending Input Or Adhoc Charge Estimate |
| "Correct a previous period using cumulative tiers." | Retrospective Charge Estimate |
| "Apply minimum commitment or cap." | Min Or Max Feature Estimate |
| "Convert USD charge to INR invoice." | FX Conversion Estimate |
| "What is invoice after waiver?" | Waiver Impact Estimate |
| "How does credit note affect amount?" | Credit Note Impact Estimate |
