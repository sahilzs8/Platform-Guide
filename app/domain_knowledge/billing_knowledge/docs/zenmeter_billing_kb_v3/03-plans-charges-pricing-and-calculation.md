---
title: Plans, Charges, Pricing, and Calculation
doc_type: entity_workflow_reference
domain: charge
related_domains: [plan, item_master, pricing, cadence, conditions, transaction_upload, approval, invoice]
keywords: [plan, contract, charge, fee, pricing, rate, unit amount, tiered, flat charge, percentage charge, cadence, condition, calculated charge]
---

# Plans, Charges, Pricing, and Calculation

Plans and charges turn commercial agreements into calculated billable amounts. A plan defines the contract context. A charge defines how an amount is calculated.

## Plan / Contract

A plan or contract groups commercial terms for a customer. Charges should fit within the plan's customer, validity period, and commercial scope.

### Plan Name

Required: Yes  
Meaning: User-facing name of the contract or commercial plan.  
Billing impact: Used when selecting a plan during charge setup.  
Example: `ACME Enterprise Plan FY26`

### Customer

Required: Yes  
Meaning: Customer or hierarchy entity covered by the plan.  
Billing impact: Charges under the plan should apply to the same customer context.  
Example: `ACME Payments India Pvt Ltd`

### Valid From

Required: Yes  
Meaning: Start date from which the plan is valid.  
Billing impact: Charges should not start before this date.  
Example: `2026-04-01`

### Valid To

Required: Optional  
Meaning: End date for the plan.  
Billing impact: Helps prevent charges beyond the contract period.  
Example: `2027-03-31`

### Description And Attachments

Required: Optional  
Meaning: Supporting commercial context and contract evidence.  
Billing impact: Helps approvers validate charge setup.  
Example: `Signed pricing annex`

## Charge

A charge is a billing rule that calculates a billable amount from fixed fees, transaction data, usage volume, percentages, tiers, conditions, or expressions.

### Charge Name

Required: Yes  
Meaning: Name of the fee or billing rule.  
Billing impact: Appears in review, invoice detail, and reports.  
Example: `Successful Transaction Fee`

### Customer

Required: Yes  
Meaning: Customer or hierarchy entity to which the charge applies.  
Billing impact: Determines whose activity or commercial terms are billed.  
Example: `ACME Payments India Pvt Ltd`

### Plan

Required: Yes  
Meaning: Contract or plan authorizing the charge.  
Billing impact: Charge validity should fit within the plan period.  
Example: `ACME Enterprise Plan FY26`

### Item Master

Required: Yes  
Meaning: Product/service item represented by the charge.  
Billing impact: Controls invoice line-item meaning and accounting/tax context.  
Example: `Transaction Processing Fee`

### Charge Type / Pricing Type

Required: Yes  
Meaning: Calculation model used by the charge.  
Billing impact: Determines which pricing fields are needed and how the amount is calculated.  
Example: `UNIT_AMOUNT_CHARGE`

### Config / Pricing Values

Required: Yes  
Meaning: Pricing details for the selected charge type.  
Billing impact: Contains values such as amount, rate, tiers, selected attribute, or expression variables.  
Example: `Unit rate = INR 3`

### Currency

Required: Yes  
Meaning: Currency in which the charge is calculated.  
Billing impact: Drives charge display, invoice handling, FX decisions, and reconciliation.  
Example: `INR`

### Valid From

Required: Yes  
Meaning: First date the charge can apply.  
Billing impact: Transactions or periods before this date should not produce this charge.  
Example: `2026-04-01`

### Valid To

Required: Optional  
Meaning: Last date the charge applies.  
Billing impact: Ends future billing without deleting history.  
Example: `2027-03-31`

### Effective Date

Required: Required when editing an existing charge  
Meaning: Date from which the edited charge version should apply.  
Billing impact: Preserves historical billing instead of silently changing past periods.  
Example: `2026-07-01`

### Conditions / Rules

Required: Optional  
Meaning: Filters that decide which records are eligible.  
Billing impact: Only matching transactions or records contribute to the charge.  
Example: `transaction_status = SUCCESS`

### File Schema

Required: Conditional  
Meaning: Uploaded transaction schema used by file-based charges.  
Billing impact: Required when the charge calculates from uploaded data fields.  
Example: `Payment transactions schema`

### Attachments

Required: Optional  
Meaning: Pricing sheet, contract, or approval evidence.  
Billing impact: Helps approvers and auditors validate the charge.  
Example: `pricing-annex.pdf`

## Cadence

Cadence controls when recurring charges calculate.

### Charge Frequency

Required: Yes  
Meaning: Whether the charge is one-time or recurring.  
Billing impact: Controls whether cadence metadata is required.  
Example: `RECURRING`

### Cadence

Required: Required for recurring charges  
Meaning: Billing rhythm such as monthly, quarterly, half-yearly, or yearly.  
Billing impact: Determines calculation periods.  
Example: `monthly`

### Step

Required: Required for recurring charges  
Meaning: Multiplier for cadence interval.  
Billing impact: `step = 2` with monthly means every two months.  
Example: `1`

### Calculation Point

Required: Optional  
Meaning: Whether calculation runs at the start or end of a period.  
Billing impact: Affects when charges become available for approval and invoicing.  
Example: `end`

### Charge Ends On

Required: Required for recurring charges  
Meaning: End condition based on date or number of occurrences.  
Billing impact: Stops future recurrence.  
Example: `12 occurrences`

## Pricing Types

Some teams use business labels that differ from the platform pricing type names. Use the table below to map common business language to the charge types used in setup.

| Business label users may say | Platform pricing type | What it generally means |
|---|---|---|
| Adhoc | Pending Input Charge | Amount is provided later by a user instead of being calculated from a file or formula. |
| Manual charge | Not a charge configuration pricing type | Direct calculated amount entered from Billing Calculations for a specific customer, item, month, and year. |
| Composite | Expression Charge | Final amount is built from multiple variables, constants, or dependent charges. |
| Fixed Percentage | Percentage Charge | A fixed percentage is applied to a selected transaction value or amount. |
| Fixed Unit Based | Unit Amount Charge | A fixed amount is charged per unit, event, record, or transaction. |
| Fixed Value | Flat Charge | A fixed amount is charged for a period or one-time event. |
| Flat / Volume Tiered | Range Charge | A single range or band is selected from the evaluated value or volume, then that matched band's flat amount, percentage, or unit price is applied. |
| Progressive Tiered / Slab | Tiered Charge with incremental/progressive behavior | Each slab is applied progressively instead of using only one slab for the full amount or volume. |
| Retrospective | Retrospective Charge | Prior-period activity is recalculated or adjusted after the fact. |

When users say `composite`, `adhoc`, `flat/volume tiered`, or `progressive slab`, confirm how the platform charge type and config are actually set up before assuming the calculation method.

### Flat Charge

Use when the customer pays a fixed amount for a period or one-time event.

```text
Monthly platform fee = INR 50,000
Calculated charge = INR 50,000
```

Required conceptually: amount, currency, validity, and cadence if recurring.

What changes the calculation:

- Fixed amount configured in the charge config.
- Whether the charge is one-time or recurring.
- Validity dates and recurrence window.
- Optional file-backed rules if the setup depends on filtered records.

Usually file-dependent: Optional.

Common validation-sensitive points:

- Negative amount is not valid.
- If rules depend on file attributes, file schema and valid rule attributes must exist.

### Unit Amount Charge

Use when the customer pays a fixed rate per unit, event, or transaction.

```text
Billable units from formula = 17,500
Unit rate = INR 2
Calculated charge = 17,500 x 2 = INR 35,000
```

Required conceptually: pricing type, currency, file/report source, selected attribute source or formula, unit amount, validity, and cadence if recurring. Conditions are required when only selected records should count.

UI field mapping:

| UI field | Meaning |
|---|---|
| Pricing Type = Fixed Unit Based | Creates a unit amount style charge. Backend charge type is `UNIT_AMOUNT_CHARGE`. |
| Use attribute source as = Sum | Aggregates the numeric expression result across eligible rows. Use when the selected fields are counts or amounts. |
| Use attribute source as = Count | Counts eligible rows or records. Use when each row represents one billable unit. |
| Set List to choose Attributes from | Source file schema/report whose fields can be used. |
| Set Attribute Source | Attributes available for formula construction. |
| Formula | Expression that creates the billable base value before the unit rate is applied. |
| Unit Amount | Per-unit rate. Must be greater than zero. |

What changes the calculation:

- Unit amount or rate.
- Which attribute or count is treated as the billable unit.
- Whether the source aggregation is `Sum` or `Count`.
- Formula expression used to derive the billable base value.
- Conditions that include or exclude records.
- File schema and source data quality.
- Recurring cadence and calculation point.
- Optional discount, minimum/maximum commitment, max amount, waiver, FX, or escalation settings.
- Recurring discount schedule fields such as step, occurrence count, and occurrence frequency.
- Charge-level max amount start date and whether a partner/customer-level max amount already exists.

Usually file-dependent: Yes.

Typical required inputs:

- Pricing type: `Fixed Unit Based`
- Unit amount
- Currency
- Source report or file schema
- Attribute source or formula
- Validity dates
- Recurring cadence fields when the charge is recurring
- Conditions where applicable

Common validation-sensitive points:

- Unit amount cannot be zero or missing.
- Wrong source field or condition can make the charge calculate zero.
- A formula cannot start or end with an operator.
- Mixing count fields and amount fields in one formula can be valid technically but should be used only when the commercial rule explicitly requires it.
- Recurring discounts need schedule metadata. Missing step, occurrence count, or occurrence frequency can block creation.
- Charge-level max amount requires a valid starting date. It can be rejected if an active partner/customer-level max amount config already exists for the same partner.

### Percentage Charge

Use when the fee is a percentage of a selected amount or value.

```text
Eligible base amount = INR 12,00,000
Rate = 1.75%
Calculated charge = 12,00,000 x 1.75 / 100 = INR 21,000
```

Required conceptually: pricing type, currency, file/report source, selected amount attribute or formula, percentage rate, validity, and cadence if recurring. Conditions are required when only selected records should contribute to the base amount.

UI field mapping:

| UI field | Meaning |
|---|---|
| Pricing Type = Fixed Percentage | Creates a percentage style charge. Backend charge type is `PERCENTAGE_CHARGE`. |
| Use attribute source as = Sum | Aggregates the selected amount expression across eligible rows. This is the usual mode for amount-based percentage charges. |
| Use attribute source as = Count | Counts eligible rows. Use only if the commercial rule explicitly applies percentage to a count-derived base. |
| Set List to choose Attributes from | Source file schema/report whose fields can be used. |
| Set Attribute Source | Amount fields available for formula construction. |
| Formula | Expression that creates the eligible base amount before the percentage is applied. |
| Percentage | Rate applied to the eligible base amount. |

What changes the calculation:

- Percentage configured in the charge config.
- Selected transaction attribute or amount source.
- Whether the source aggregation is `Sum` or `Count`.
- Formula expression used to derive the eligible base amount.
- Conditions that decide which records contribute.
- File schema and aggregation logic.
- Recurring cadence and billing period.
- Optional discount, commitment, max amount, waiver, FX, or escalation settings.

Usually file-dependent: Yes.

Typical required inputs:

- Pricing type: `Fixed Percentage`
- Percentage rate
- Currency
- Source report or file schema
- Amount attribute source or formula
- Validity dates
- Recurring cadence fields when the charge is recurring
- Conditions where applicable

Common validation-sensitive points:

- Percentage above 100 is rejected.
- Applying percentage to the wrong source field leads to incorrect billing.
- Formula cannot start or end with an operator.
- Avoid mixing count and amount fields in a percentage formula unless the commercial rule explicitly requires it.
- Recurring discounts and charge-level max amount follow the same validation-sensitive rules as unit amount charges.

### Tiered Charge

Use when pricing changes as volume or value crosses thresholds.

```text
0 - 10,000 transactions: INR 3 each
10,001 - 50,000 transactions: INR 2.5 each
Volume: 12,000 transactions

Incremental calculation:
10,000 x 3 = INR 30,000
2,000 x 2.5 = INR 5,000
Total = INR 35,000
```

Required conceptually: thresholds, rates, tiering strategy, selected volume/value source, and currency.

UI field mapping for progressive tiered setup:

| UI field | Meaning |
|---|---|
| Pricing Type = Progressive Tiered (Slab) | Creates a tiered charge where usage/value is consumed across slabs progressively. Backend charge type is `TIERED_CHARGE`. |
| Hierarchy at which pricing is applied | Level where slab progression is tracked, such as Group, Customer, Merchant, or Account depending on hierarchy setup. |
| Reset Frequency | Frequency at which tier progression resets. Supported reset values include monthly, quarterly, half-yearly, and yearly. |
| Configure start date | Starts the first tier processing cycle. For a monthly cycle starting `01/04/2026`, the first cycle ends `30/04/2026`. |
| Choose from existing tiered based prices | Reuses an existing tier config if hierarchy, reset frequency, and slab currency are compatible. |
| Define custom tiering | Creates new tiers directly in this charge setup. |
| Tiering is based on = Unit Price | Each unit consumed in a slab is multiplied by that slab's unit price. |
| Tiering is based on = Percentage | Each amount/value consumed in a slab is multiplied by that slab's percentage. |
| Tiering is based on = Flat Pricing | Uses flat slab amounts according to the configured tier behavior. |
| From / To | Lower and upper slab boundaries. Non-final tiers need an upper boundary. |
| Slab currency | Currency used to evaluate tier thresholds. Can differ from charge currency if FX setup exists. |
| Use attribute source as = Sum | Aggregates a numeric source field or expression before tiering. |
| Use attribute source as = Count | Counts eligible rows/events before tiering. |
| Set List to choose Attributes from | Source report/file schema used by tiering and conditions. |
| Set Attribute Source | Source field used as the usage or amount basis. |

What changes the calculation:

- Tier boundaries such as `minimum_amount` and `maximum_amount`
- The pricing basis used inside each tier
- Transaction attribute used for evaluation
- Tiering strategy such as incremental/progressive or batch/all-volume
- Grouping hierarchy level and reset frequency for recurring tier windows
- Slab currency and exchange-rate setup where slab evaluation uses a separate currency

Usually file-dependent: Yes.

Typical required inputs:

- Pricing tiers
- Transaction attribute
- Grouping hierarchy level
- Reset frequency
- Start and end frequency dates
- Slab currency for slab-based setups

Two important commercial patterns:

- Flat / volume tiered:
  One tier or rate can apply based on the overall band reached, or tiers can use flat amounts.
- Progressive / slab tiered:
  Each slab is applied progressively, so different portions of volume or value can be charged at different rates.

The exact outcome depends on tier strategy and tier config. If the charge owner is unsure whether the setup is progressive or all-volume, review the tier strategy before relying on the amount.

Common validation-sensitive points:

- Tiers must be continuous and should not overlap.
- Reset frequency is required for recurring tier windows.
- Grouping hierarchy level and start/end frequency dates are required for tiered recurring setups.
- Slab currency must be valid when slab-based configuration uses it.

Progressive example:

```text
Tier basis: Unit Price
Slab currency: INR
Reset frequency: Monthly
Prior cycle consumption: 0

Tier 1: 0 - 10,000 at INR 2
Tier 2: 10,001 - 20,000 at INR 1.5
Tier 3: 20,001 and above at INR 1

Eligible usage for April 2026 = 25,000

Tier 1 charge = 10,000 x 2 = INR 20,000
Tier 2 charge = 10,000 x 1.5 = INR 15,000
Tier 3 charge = 5,000 x 1 = INR 5,000

Calculated charge = INR 40,000
```

### Range Charge

Use when one amount or rate applies based on the range where a value falls.

```text
Monthly transaction value = INR 8,00,000
Range: INR 5,00,001 - INR 10,00,000
Applied monthly fee = INR 15,000
```

Common mistake: overlapping ranges.

What changes the calculation:

- Which range the evaluated amount falls into.
- Value source or evaluation attribute.
- Charge amount or rate configured for that range.

Usually file-dependent: Yes.

In the UI, this can appear as `Flat/Volume Tiered`. The important distinction from `Progressive Tiered (Slab)` is that the full evaluated value selects one matching band. The platform does not charge each lower band separately for this range-style calculation.

Supported band charge types:

- `Flat Pricing`: charge is the configured flat amount for the matched band.
- `Percentage`: charge is evaluated amount x matched percentage / 100.
- `Unit Price`: charge is evaluated amount x matched unit price.

Example with flat pricing:

```text
Pricing Type: Flat/Volume Tiered
Range charge is based on: Flat Pricing
Aggregated evaluated amount: 8,500

Band 1: 0 - 10,000, flat amount INR 5,000

8,500 falls in Band 1.
Calculated charge = INR 5,000
```

Validation-sensitive points:

- At least one pricing tier is required.
- The transaction attribute used for evaluation is required.
- Tiers must be continuous and in order.
- Every non-final tier needs a maximum amount.
- Only the final tier can be open-ended.
- Flat amount, unit price, and percentage must be non-negative; percentage cannot exceed 100.

### Step Charge

Use when pricing changes at configured time or milestone steps.

```text
First 3 months: INR 25,000 per month
Month 4 onward: INR 40,000 per month
```

Common mistake: using step pricing for volume tiers.

What changes the calculation:

- Step boundaries and configured values.
- Transaction attribute used to evaluate step position where relevant.
- Grouping hierarchy level and recurring reset window.

Usually file-dependent: Often yes.

Common validation-sensitive points:

- Grouping hierarchy level is required for step charge.
- Start and end frequency dates are required for recurring step setups.
- Step values must be continuous and logically ordered.

### Selective Charge

Use when only selected records or attributes should produce a charge.

```text
Charge only records where:
payment_method = UPI
transaction_status = SUCCESS
```

Common mistake: conditions conflict and produce no eligible records.

What changes the calculation:

- Selection method
- Charge options
- Evaluation attribute where the setup requires it
- Conditions and record eligibility

Usually file-dependent: Yes.

Common validation-sensitive points:

- Invalid selection method is rejected.
- Some percentage-style selective options require an evaluation attribute.

### Expression Charge

Use when the amount is derived from multiple variables, constants, attributes, or dependent charges.

```text
Base Fee = INR 50,000
Usage Fee = INR 36,000
Promotional Credit = INR 5,000
Expression Charge = Base Fee + Usage Fee - Promotional Credit
Total = INR 81,000
```

Common mistake: using expressions when a simpler charge type would be easier to review.

What changes the calculation:

- The expression formula itself.
- Variable definitions and whether they are constants, attributes, or dependent charges.
- Dependency mapping between parent composite charge and referenced sub-charges.
- Optional sub-calculation such as percentage or tiered logic applied after the expression result.
- Whether referenced sub-charges are excluded from total as internal building blocks.

Usually file-dependent: No for the parent expression itself, but referenced child charges may be file-dependent.

Typical required inputs:

- Expression
- Variables
- Valid referenced sub-charges where surcharge variables are used
- Matching cadence expectations when recurring

Important behavior:

- File schema is not allowed on the expression charge itself.
- Attribute select is not allowed on the expression charge itself.
- Cadence compatibility is validated between the parent composite charge and every referenced surcharge.
- If the parent composite is recurring and the surcharge is not summed:
  - same cadence as parent: exact parent-period match is expected
  - surcharge cadence finer than parent: allowed, and the latest child activation inside the parent period is used
  - surcharge cadence coarser than parent: not allowed
- If a surcharge variable uses `SUM`, the system maps all child activations that fall inside the parent period.
- If the parent composite is one-time, the system tries to map each surcharge to a single valid activation without period matching.
- Composite creation or edit fails if any surcharge variable cannot be mapped to a valid child period.
- Composite creation or edit also fails if mapping is ambiguous and more than one child activation matches where a single match is required.
- Some composite charges support sub-calculation patterns such as percentage or tiered logic on top of the expression base.

Recurring cadence examples:

| Composite cadence | Surcharge cadence | SUM used? | Result |
|---|---|---|---|
| Monthly | Monthly | No | Allowed. Exact month-to-month match. |
| Quarterly | Monthly | No | Allowed. Latest monthly child activation inside the quarter is used. |
| Quarterly | Monthly | Yes | Allowed. All monthly child activations inside the quarter are aggregated. |
| Yearly | Monthly | Yes | Allowed. Monthly child activations inside the year can be aggregated. |
| Monthly | Quarterly | No | Not allowed. Child cadence is coarser than parent cadence. |
| Monthly | Yearly | No | Not allowed. Child cadence is coarser than parent cadence. |

Practical setup guidance:

- Keep surcharge cadence the same as the composite whenever possible.
- Use `SUM` when the surcharge is more frequent than the composite and the parent should use the full period total.
- Avoid using a surcharge whose cadence is less frequent than the composite.
- `Step` also affects compatibility because the platform uses effective cadence, not only the base label. For example, monthly with step 3 behaves like a quarterly interval.

This is the closest platform equivalent to what many business users call a `composite` charge.

### Pending Input Charge

Use when the platform cannot calculate the final amount until a user provides input.

Unlike a manual charge, pending input is configured upfront as a plan/customer charge. The amount is supplied later for a billing period.

```text
Charge: Implementation Support Fee
Required input: approved support amount
User-provided amount: INR 25,000
```

Common mistake: leaving input unresolved before invoice generation.

What changes the calculation:

- The manually entered amount.
- The period and approval timing for that entered amount.
- Whether the charge remains unresolved during invoice generation.

Usually file-dependent: No.

Important behavior:

- In the UI this appears as pricing type `Adhoc`; in the backend it is stored as `PENDING_INPUT_CHARGE`.
- File schema is not allowed.
- Attribute select is not allowed.
- Conditions are not used for the pending-input amount.
- Amount is not entered during charge configuration; the UI disables the amount field and backend validation rejects an amount in the config.
- After charge configuration approval, the charge appears under `Billing Calculations > Pending Charges` for the relevant period until the amount is supplied.
- Providing the amount later creates a draft calculated charge and triggers calculated-charge approval.
- If the entered amount is wrong, `Reprocess Reject` can return the charge to the pending-input state so the amount can be entered again.

This is the closest platform equivalent to what many users call an `adhoc` charge.

### Retrospective Charge

Use when a prior period needs backdated calculation or correction.

```text
April 2026 pricing was updated after billing.
Retrospective charge calculates the adjustment for April activity.
```

Common mistake: creating retrospective adjustments without a clear approval reason.

What changes the calculation:

- Historical period being corrected.
- Grouping hierarchy level and reset-frequency window.
- Transaction attribute and tier/window config used to recompute historical values.
- Any related FX or source-data correction that affects the prior period.

Usually file-dependent: Often yes.

Typical required inputs:

- Grouping hierarchy level
- Reset frequency
- Start and end frequency dates
- Transaction attribute
- Tier/window configuration where applicable

Common validation-sensitive points:

- Grouping hierarchy level is required.
- Reset frequency is required.
- Start and end frequency dates are required.

This type should be used when historical correction logic needs to be preserved as a tracked billing action rather than silently editing the past.

## Pricing-Type Selection Guide

Use this decision guide when the commercial agreement is clear but the correct pricing type is not obvious.

| If the agreement says... | Start with... | Watch out for... |
|---|---|---|
| Charge a fixed amount every month | Flat Charge | Make sure recurrence and dates are aligned. |
| Charge a fixed amount per transaction or unit | Unit Amount Charge | Confirm the correct count/quantity source and conditions. |
| Charge a fixed percentage of value | Percentage Charge | Confirm the value source and that percentage is <= 100. |
| Charge different rates once thresholds are crossed | Tiered Charge | Confirm incremental/progressive vs all-volume behavior. |
| Choose one amount based on the band reached | Range Charge | Ranges must not overlap. |
| Change pricing across milestones or step windows | Step Charge | Do not confuse milestone steps with volume tiers. |
| Bill only a selected subset of records | Selective Charge | Conditions and selection method must be compatible. |
| Build one charge from other charges or variables | Expression Charge | Check dependency mapping and cadence compatibility. |
| Enter amount later after manual review | Pending Input Charge | It will remain unresolved until the input is provided. |
| Correct a previously billed or calculated period | Retrospective Charge | Historical correction must be justified and auditable. |

## Charge Creation Workflow

1. Confirm the customer is active.
2. Confirm the plan is active and covers the intended charge validity period.
3. Confirm the item master represents the invoice line or billing category.
4. Select charge type and pricing values.
5. Configure currency, validity, cadence, and end condition.
6. Select file schema and source attributes for transaction-based charges.
7. Add conditions to include only eligible records.
8. Add attachments or notes for approvers.
9. Submit for approval if required.

## How Calculation Works

| Pricing type | Simple formula |
|---|---|
| Flat | Charge = fixed amount |
| Unit amount | Charge = eligible unit count x unit rate |
| Percentage | Charge = eligible amount x percentage rate |
| Tiered | Charge = volume/value applied to configured tiers |
| Expression | Charge = formula result from configured variables/dependencies |

## Charge Example

```text
Charge Name: Successful Transaction Fee
Customer: ACME Payments India Pvt Ltd
Plan: ACME Enterprise Plan FY26
Item Master: Transaction Processing Fee
Charge Type: UNIT_AMOUNT_CHARGE
Currency: INR
Unit Rate: 3
Condition: transaction_status = SUCCESS
Charge Frequency: RECURRING
Cadence: monthly
Step: 1
Calculation Point: end
Valid From: 2026-04-01
Charge Ends On: 12 occurrences

March 2026 successful transactions: 12,000
Calculated charge: 12,000 x INR 3 = INR 36,000
```

## Common Mistakes

| Mistake | Impact | Fix |
|---|---|---|
| Plan dates do not cover charge dates | Charge may be invalid for intended period. | Align plan and charge validity. |
| Wrong item master | Invoice line becomes misleading. | Select the item that best represents the fee. |
| Missing cadence metadata | Recurring charge cannot calculate reliably. | Provide cadence, step, and end condition. |
| Missing file schema | Transaction-based charge cannot read source fields. | Select file schema before attributes. |
| Conditions exclude all records | Charge may calculate zero or remain pending. | Test conditions with sample data. |
| Overlapping active charges | Risk of duplicate billing. | Review same customer, item, period, and conditions. |
