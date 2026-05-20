---
title: Transactions, Approvals, Invoices, and Sync
doc_type: workflow_reference
domain: invoice
related_domains: [transaction_upload, charge, approval, invoice_grouping, waiver, fx, oracle_sync, reporting]
keywords: [transaction upload, calculated charge, approval, invoice, invoice generation, waiver, oracle, sync, file processing, ERP]
---

# Transactions, Approvals, Invoices, and Sync

This page covers the operational flow after setup: upload data, calculate charges, approve charges, generate invoices, and sync finalized invoices to finance systems where enabled.

## Approval Stages In The Billing Lifecycle

Approval is configurable. A tenant can have one or more approval levels for a controlled action, and some actions may be configured to apply directly. Users should therefore think of approval as a lifecycle gate, not as one fixed screen or one fixed number of steps.

The main approval gates are:

| Approval gate | What is being approved | What approval allows next |
|---|---|---|
| Configuration approval | Customer, item master, plan, or charge create/edit/delete. | The approved configuration can be used by downstream setup, calculation, or invoicing. |
| File upload approval | Uploaded transaction or usage file. | The file can proceed into validation, transformation, and charge processing. |
| Calculated charge approval | Billing amount created from a charge configuration, source data, manual input, or calculation run. | The calculated charge becomes eligible for invoice creation. |
| Invoice approval | Invoice batch created from approved charges. | The invoice becomes finalized as `invoiced` and can move to finance/export/sync where enabled. |
| Waiver or correction approval | Invoice waiver, credit note, or other adjustment. | The adjustment becomes effective according to its workflow. |

Important distinction:

- Approving a charge configuration does not approve any future calculated amount.
- Approving an uploaded file does not approve the calculated charges produced from that file.
- Approving a calculated charge does not finalize an invoice.
- Creating an invoice from approved charges creates an invoice batch that can still require invoice approval.
- Only final invoice approval makes the invoice `invoiced`.

## Transaction Upload

Transaction or usage uploads supply source data for file-based and usage-based charges.

This is one of the most important operational areas in the platform because many charge amounts are only as reliable as the uploaded file, selected schema, and event period.

## What Uploads Affect

Uploads can affect:

- Which records are available for charge calculation.
- Which transaction attributes conditions can use.
- Which month or year receives the calculated charges.
- Whether percentage, unit, range, tiered, step, or selective charges can calculate at all.
- Whether invoice totals and reconciliation results are correct later.

If the upload is wrong, the charge may:

- remain pending
- calculate as zero
- calculate incorrectly
- fail processing
- appear in the wrong period

## File-Driven Versus File-Independent Charges

Not every charge depends on an uploaded file.

| Charge behavior | Typical examples | Upload dependency |
|---|---|---|
| File-driven | Percentage, unit amount, selective, range, many tiered or step charges | Upload is usually required because the charge reads source data fields. |
| Sometimes file-driven | Flat charge | Some flat charges are file-independent, but flat charges can also use file-backed counting or filtered rules. |
| File-independent | Manual charge, pending input / adhoc, expression / composite parent charge | These do not use a file schema on the parent charge itself, though referenced child charges may still depend on files. |

When a user says “the charge did not calculate,” first confirm whether that charge actually needs a file for the selected billing period.

## Manual Charges

A manual charge is a direct billing amount entered from Billing Calculations for a customer, item master, currency, month, and year. It is not a charge configuration pricing type and does not use file schema, source attributes, formulas, tiers, or transaction aggregation.

Required manual charge inputs:

| Input | Meaning |
|---|---|
| Charge name | Name shown for the manual calculated charge row. It cannot be blank. |
| Customer | Billing customer or hierarchy entity receiving the charge. |
| Item master | Item classification used later on the invoice line. |
| Year and month | Billing period for the manual charge. |
| Currency | Currency of the entered amount. |
| Amount | Direct billing amount. It must be greater than zero. |
| Description | Optional business explanation or evidence context. |

Important behavior:

- Manual charge is stored as a calculated charge of type `manual_charge`.
- It starts as a calculated charge row and enters the configured approval workflow.
- It is eligible for invoice creation only after calculated charge approval.
- Approving a manual charge does not approve the invoice; invoice approval remains a separate gate.
- Active partner-level max amount caps can reduce the final billed amount.

Example:

```text
Manual charge entered = INR 5,000
Partner-level max cap available for the period = INR 3,500
Final billable manual charge can become INR 3,500
Reason: the direct amount is still subject to active partner-level max amount control.
```

## Manual Charge Versus Adhoc Charge

Users may use `manual` and `adhoc` loosely, but these are different platform flows.

| Aspect | Manual charge | Adhoc / pending input charge |
|---|---|---|
| Where it is created | Billing Calculations using `+ Add Manual Charge`. | Charges setup using pricing type `Adhoc` / `Pending Input Charge`. |
| Backend type | Calculated charge type `manual_charge`. | Charge configuration type `PENDING_INPUT_CHARGE`; later creates a calculated charge. |
| Amount timing | Amount is entered at manual charge creation. | Amount is not allowed during charge configuration; user provides it later for a specific billing period. |
| Plan relationship | Does not create a reusable plan charge configuration. | Belongs to the normal charge configuration model with customer, plan, item, validity, and cadence. |
| File dependency | File-independent. | File-independent; `file_schema_id` is not allowed. |
| Attribute/formula dependency | No attribute select, formula, tier, or transaction aggregation. | No file attribute select or formula for the pending-input amount. |
| Period handling | User selects year and month directly. | Amount is supplied against the charge config's cadence activation for the event month/year. |
| Approval | The created manual calculated charge enters calculated-charge approval. | Providing the pending input creates a draft calculated charge, then triggers calculated-charge approval. |
| Correction path | Use calculated-charge rejection/reprocess behavior for the manual row. | Use `Reprocess Reject` to send the period back to `Pending Charges`, then enter the corrected amount. |
| Best use | One-off operational adjustment that should not become a configured recurring charge. | A known charge obligation exists, but the amount must be supplied later by a user or finance team. |

Example distinction:

```text
Manual charge:
User directly adds INR 5,000 for ACME Payments Group in April 2026 from Billing Calculations.

Adhoc / Pending Input charge:
User configures "Implementation Support Fee" on the plan without an amount.
For April 2026, finance later enters INR 25,000 as the pending input.
The platform then creates a calculated charge for approval.
```

Adhoc charges can be invoiced with other approved lines. For example, an approved adhoc charge of INR 240 and an approved credit note of INR -200 can be selected together from `Approved Charges` and sent through bulk invoice creation, producing a net invoice total of INR 40 before any invoice-level changes.

### File

Required: Yes  
Meaning: Source file to upload.  
Billing impact: Provides records used for validation, transformation, and charge calculation.  
Example: `march_transactions.csv`

What to check:

- File is for the intended billing period.
- File is not an older or duplicate version by mistake.
- File content matches the schema selected during upload.

### File Type

Required: Yes  
Meaning: Business category of uploaded file.  
Billing impact: Determines how the platform interprets the file.  
Example: `billing`

What changes because of it:

- Which upload flow or validation path applies.
- Which schemas are available.
- Which downstream charges can use the file.

### File Schema

Required: Yes  
Meaning: Expected column structure.  
Billing impact: Allows the platform to validate headers and map fields used by charges.  
Example: `Payment transactions schema`

What changes because of it:

- Which headers are expected.
- Which fields charges can use in conditions or attribute selection.
- Whether transformation can convert rows into usable charge input.

Important behavior:

- Wrong schema can fail at header validation even if the file looks structurally correct.
- Even with correct headers, the wrong schema can still break downstream charge logic if field meaning differs.
- File-driven charges rely on schema fields for conditions, counts, amounts, and selected attributes.

### Event Month And Event Year

Required: Yes  
Meaning: Billing or activity period represented by the file.  
Billing impact: Used to calculate charges for the correct period.  
Example: `March 2026`

What changes because of it:

- Which billing period receives the calculated charges.
- Which recurring charge cycle can consume the file.
- Whether invoice and report totals appear in the expected month.

Important behavior:

- Wrong event period can make the charge appear “missing” even when processing succeeds.
- Retrigger or reprocess actions may still expect a valid month/year pairing.

### File Content

Required: Depends on schema  
Meaning: Rows and columns required by the configured schema.  
Billing impact: Missing or invalid columns can block validation or calculation.  
Example columns: `transaction_id`, `transaction_date`, `transaction_status`, `transaction_amount`, `merchant_id`

Common high-impact column categories:

| Column category | Why it matters |
|---|---|
| Record ID | Helps identify duplicates and debug row-level issues. |
| Date | Supports period correctness, reporting, and charge timing. |
| Customer / merchant ID | Needed when activity maps to child entities. |
| Amount or value field | Needed for percentage, range, and value-based calculations. |
| Status | Frequently used in conditions such as successful or failed transactions. |
| Method or channel | Commonly used for selective pricing or charge filtering. |

## Before Uploading

Use this checklist before relying on file-based calculation:

1. Confirm the file belongs to the correct business period.
2. Confirm the file type and file schema.
3. Confirm required headers are present and correctly named.
4. Confirm dates, amounts, and statuses use expected formats and values.
5. Confirm any file-driven charges for the period are already active.
6. Confirm the file is not a duplicate of an already-processed version unless the goal is correction or reprocessing.
7. Confirm conditions in relevant charges actually match values present in the file.

## Upload Processing Flow

Typical flow:

```text
initiated
uploaded
pending_approval
approval_accepted
header_validation_success
transformation_success
charge_calculations_pending
charge_processing
charges_processed
```

If validation or processing fails, correct the file, schema, or configuration before reprocessing.

In the UI, the user normally sees this flow as:

```text
Billing > Transactions Upload > New Upload
-> select year, month, file type, file schema, and file
-> submit upload
-> file appears on Files tab
-> if approval is enabled, file appears on Pending Approval tab
-> approver selects the file and approves or rejects it
-> user verifies status on Files tab
```

Visible file statuses include `Pending Approval`, `Transformation Success`, `Charges Processed`, `Transformation Failed`, and `Header Validation Failed`. `Transformation Success` means the file was converted into usable data; `Charges Processed` is the stronger signal that calculated charge generation has completed for that file.

### What Each Stage Means

| Stage | Meaning | What usually matters next |
|---|---|---|
| initiated | Upload record was created. | Complete file upload. |
| uploaded | File is present but not yet fully processed. | Wait for approval or pipeline start. |
| pending_approval | Upload needs approval before continuing. | Approver action is required. |
| approval_accepted | Approval completed. | Validation and transformation can continue. |
| header_validation_success | File headers matched the schema. | Transformation can begin. |
| header_validation_failed | Columns do not match expected schema. | Fix headers or select correct schema. |
| transformation_success | Raw rows were converted into usable structured data. | Charge calculation can proceed. |
| transformation_failed | Row values could not be interpreted correctly. | Fix data types, missing values, or formatting. |
| charge_calculations_pending | File is ready for charge calculation. | Wait or trigger charge processing if applicable. |
| charge_processing | Platform is applying charge logic to the processed data. | Wait. |
| charges_processed | Calculated charges were created from the file. | Review calculated charges. |
| charge_processing_failed | Charge logic failed after transformation. | Check charge configuration, conditions, and dependencies. |
| blocked | Dependency or workflow rule prevents progress. | Resolve the blocking dependency. |
| deleted | File is removed from active use but preserved for audit. | Confirm replacement or corrected file path. |

### Where Failures Usually Happen

| Failure area | Typical cause |
|---|---|
| Header validation | Wrong schema, renamed columns, missing headers |
| Transformation | Invalid dates, bad amount formats, blank required values |
| Charge processing | Wrong charge setup, missing active charge, invalid source field, conditions exclude records |
| Workflow blocking | Approval not done, dependency missing, newer file/version rule |

## How File Data Becomes Charges

Use this model to explain file-driven calculation to users:

```text
Uploaded file
-> schema validation
-> row transformation
-> fields become available to charge conditions and attribute selection
-> active charges read eligible rows
-> formula applies
-> calculated charges are created
```

Examples:

- Unit amount charge:
  eligible row count x configured unit amount
- Percentage charge:
  selected amount field sum x configured percentage
- Selective charge:
  only rows matching selected method or condition are included
- Tiered charge:
  selected attribute is evaluated against configured slabs or tiers

## Why A File Can Process But A Charge Still Fail

A successful upload does not guarantee successful charge calculation.

Typical reasons:

- Matching charge is inactive or not approved.
- Charge uses a different file schema or source field.
- Conditions exclude all records.
- File period does not match the charge’s cadence or billing window.
- File-independent parent charge depends on child charges that did not calculate.
- Tiered or retrospective setup is missing grouping or frequency metadata.

## Charge Review And Approval

Calculated charges usually require review before invoicing. Approvers should validate amount, customer, period, item, pricing evidence, source file, and calculation logic.

This is different from approving the charge configuration. A charge configuration approval makes the rule usable. Calculated charge approval accepts the amount produced for a specific period, customer, and source data context.

### Review Fields

| Field | Meaning |
|---|---|
| Customer | Entity whose activity was billed. |
| Charge Name | Billing rule that produced the amount. |
| Item Master | Invoice/product classification. |
| Billing Period | Period covered by the amount. |
| Source File | Upload or input that drove calculation. |
| Quantity / Base Amount | Count or value used in formula. |
| Rate / Pricing Config | Commercial rate or pricing rule. |
| Calculated Amount | Result to approve or reject. |
| Status | Current workflow state. |

### Approval Checklist

- Confirm customer and hierarchy level.
- Confirm billing period.
- Confirm pricing type and formula.
- Confirm quantity, amount, rate, tiers, and currency.
- Confirm source file is processed successfully.
- Confirm conditions did not include or exclude the wrong records.
- Confirm supporting documents are attached where needed.
- Approve only when the amount and business reason are clear.

### File-Driven Review Questions

Approvers and billing users should ask:

- Was the correct file used for this period?
- Did the charge read the correct source field?
- Does the count or amount in the calculation match the file data?
- Did conditions accidentally exclude valid rows?
- Is the billed customer the same as the upload activity customer, or is there hierarchy rollup?
- Is this a recalculation or replacement after reprocessing?

## Invoice Generation

Invoice generation converts approved charges into invoice batches using billing customer, invoice fields, grouping rules, waivers, and approval workflow.

### What Must Be True Before You Generate An Invoice

Users should confirm all of the following before invoice generation:

- The charges are already approved and ready for invoicing.
- The selected charges belong to the same billing period.
- The billing customer is the correct invoicing entity, especially when hierarchy rollup is used.
- Required invoice fields are configured and can be filled.
- Any waiver is valid, intentional, and supported by business evidence.
- FX setup is available if charge currency and billing currency differ.

If one of these is wrong, invoice creation may fail, approval may get rejected, or totals may look correct at line level but still be wrong for the customer being billed.

### Billing Customer

Required: Yes  
Meaning: Customer that receives the invoice.  
Billing impact: Determines invoice owner, currency context, customer metadata, and finance mapping.  
Example: `ACME Payments India Pvt Ltd`

### Selected Charges

Required: Yes  
Meaning: Approved charge lines included in the invoice.  
Billing impact: Drives invoice subtotal and line-item detail.  
Example: `Platform Fee`, `Successful Transaction Fee`

### Invoice Field Data

Required: Yes  
Meaning: Dynamic invoice fields configured for the tenant.  
Billing impact: Captures operational invoice details such as due date, posting date, invoice number, PO number, or notes.  
Example: `Due Date = 2026-04-30`

### Invoice Rule Group

Required: Optional  
Meaning: Grouping rule used to combine charges.  
Billing impact: Helps automate how approved charges become invoice batches.  
Example: `Group by billing customer`

### Waiver

Required: Conditional  
Meaning: Invoice-level reduction or discount.  
Billing impact: Reduces invoice total and may require approval.  
Example: `March promotional waiver = INR 5,000`

## What Invoice Creation Actually Decides

Invoice creation is not only a final formatting step. It decides:

- Which approved charges move together into one invoice batch.
- Which customer in the hierarchy is treated as the invoice owner.
- Which billing period the batch represents.
- Which operational fields become part of the invoice record.
- Whether the batch is waiting for invoice approval, waiver approval, rejection handling, or final sync.

Once charges are selected into an invoice batch, they move out of normal charge-review flow and into invoice workflow.

In the UI, invoice creation usually starts from approved calculated charges:

```text
Billing > Billing Calculations > Approved Charges
-> select billing month
-> use Customer View or Charge View
-> expand the billing customer if needed
-> select one or more approved charge rows
-> click Create Invoice
-> fill visible invoice fields configured for the tenant
-> click Create Invoices
-> invoice is created in Pending Invoice Approval
```

After creation, invoice approval is a separate step:

```text
Billing > Invoices
-> find the invoice by customer, filters, or status
-> expand the invoice to review charge lines
-> select the invoice
-> click Approve or Reject
-> optionally enter approval or rejection reason
-> approved invoice status becomes Invoiced
```

If the `Create Invoice` button is disabled, first check that at least one eligible approved charge row is selected for the selected month and billing customer.

## Invoice Example

```text
Billing Customer: ACME Payments India Pvt Ltd
Billing Period: March 2026

Charges:
Platform Fee = INR 50,000
Successful Transaction Fee = INR 36,000

Invoice subtotal = INR 86,000
Waiver = INR 5,000
Invoice total = INR 81,000
Status before approval = pending_invoice_approval
Status after approval = invoiced
```

## Grouped Versus Ungrouped Invoice Creation

The platform can create invoices in two broad ways:

- Grouped: approved charges are bundled using an invoice grouping rule.
- Ungrouped: approved charges are invoiced without using a predefined grouping rule.

Grouped creation is useful when invoice packaging should be repeatable and controlled. Ungrouped creation is useful when users need manual selection for a specific billing run, exception case, or fallback scenario.

In practice, this changes:

- Whether invoice composition is rule-driven or manually assembled.
- Whether the invoice run is designed for repeatability or one-off handling.
- How easily future billing runs can reproduce the same grouping behavior.
- Whether orphaned charges are more likely to appear.

## Invoice Grouping

Invoice grouping rules decide how approved charges are combined into invoice batches.

| Parameter | Meaning | Example |
|---|---|---|
| Rule Name | User-facing name for the grouping rule. | ACME Monthly Billing Rule |
| Billing Customer | Customer or hierarchy level that receives invoice. | ACME Payments India Pvt Ltd |
| Included Charges | Charges grouped by this rule. | Platform Fee, Transaction Fee |
| Included Items | Item masters eligible for grouping. | Transaction Processing Fee |
| Period / Cadence | Billing period expected for grouped charges. | Monthly |
| Status | Whether the rule is active. | active |

### How Grouping Rules Change Invoice Behavior

Grouping rules are not only labels. They decide which charges are allowed to travel together into the same invoice batch.

Grouping usually depends on:

- Billing customer receiving the invoice.
- Eligible charges or item masters.
- Billing period compatibility.

This means two charges that look similar may still land in different invoice batches if:

- They belong to different billing customers.
- They are attached to different grouping rules.
- One charge is covered by a rule and the other is left outside the rule.
- They belong to different billing months.

### What Makes A Charge Orphaned For Invoicing

A charge becomes orphaned for invoicing when it is otherwise valid for billing review but does not fit the grouping path users expect.

This often happens when:

- The charge does not match any active grouping rule.
- The charge is mapped to the wrong billing customer or hierarchy level.
- The charge is approved, but the invoice run filters are for another customer or period.
- The intended rule covers some items or charges, but not this one.

Orphaned charges should be resolved before invoice approval so invoice totals and reconciliation outputs remain explainable.

## What Invoice Fields Actually Affect

Invoice field data is more than form-filling. Different fields affect different parts of the billing outcome.

### Invoice Number

Primarily changes:

- Finance-facing identity of the invoice.
- Searchability in reports and downstream systems.

### Posting Date

Primarily changes:

- Accounting period interpretation.
- Due-date calculation when payment terms are based on posting date.
- Downstream finance timing.

### Due Date

Primarily changes:

- Receivables timeline shown to finance and customer-facing users.

In practice, users should treat due date as a finance-controlled output that stays consistent with the billing customer's payment terms.

### PO Number, Notes, And Other Dynamic Fields

Primarily change:

- Customer-specific invoice completeness.
- Approval comfort for finance teams.
- ERP readiness where those fields are mandatory downstream.

Missing or inconsistent dynamic fields often do not change the charge amount, but they can still block invoice approval or sync.

## Invoice Workflow States In Practice

### pending_invoice_approval

The invoice batch has been created and is waiting for approval.  
What it means for the user: charges are selected, but the invoice is not final yet.  
What is still allowed: invoice field data can still be corrected while the batch remains in this state.

### pending_waiver_approval

An invoice waiver is waiting for approval.  
What it means for the user: the invoice is blocked on the waiver decision, not only on charge selection.  
What to check: waiver name, amount, item classification, and business reason.

### rejected

The invoice batch was reviewed and rejected.  
What it means for the user: invoice data, waiver choice, charge selection, or supporting rationale must be corrected before resubmission.

### invoiced

The invoice batch is finalized.  
What it means for the user: included charges are now treated as invoiced and normal direct edits should not be expected. Corrections should move through approved adjustment paths.

## What Happens When A Waiver Is Added

Waivers are invoice-level reductions. They do not simply reduce the number shown on screen; they introduce their own approval-sensitive workflow.

When a waiver is added:

- The waiver amount must remain within the invoice total.
- The waiver item classification must be clear.
- The invoice can move into waiver approval flow instead of final approval flow.
- The final invoice total changes only after the waiver is accepted in workflow.

Users should think of a waiver as a controlled invoice adjustment, not as a casual discount field.

## Why Invoice Totals May Differ From What Users Expect

Users often expect invoice total to equal the visible sum of selected charges, but there are several reasons the final amount can differ:

- A waiver reduces the subtotal.
- FX conversion changes the billed currency amount.
- The selected charges belong to a different billing customer than expected.
- Some approved charges were not included because of grouping logic or filters.
- Some charges were still pending, rejected, or already invoiced.
- The review is comparing activity-level charges with a parent-level billed invoice under hierarchy rollup.

The best way to debug invoice amount confusion is:

1. Confirm the billing customer and billing period.
2. Confirm every included charge line.
3. Confirm whether any waiver is pending or approved.
4. Confirm invoice currency and FX treatment.
5. Confirm that the comparison is against the same hierarchy level and same period.

## FX And Currency

FX configuration controls conversion when charge currency and invoice/reporting currency differ.

| Parameter | Meaning | Example |
|---|---|---|
| From Currency | Currency of the source charge. | USD |
| To Currency | Billing or invoice currency. | INR |
| Rate | Conversion rate. | 83.00 |
| Effective Period | Period where the rate applies. | March 2026 |
| Rate Type | Platform/default, customer-specific, or fallback. | customer-specific |
| Customer | Customer using an override, if applicable. | ACME Payments India Pvt Ltd |

Example:

```text
Charge amount: USD 1,000
Billing currency: INR
FX rate: 83.00
Converted amount: INR 83,000
```

## What FX Actually Changes

FX does not only change the displayed amount. It can change:

- The finance-facing invoice total.
- The reconciliation amount expected by operations and finance teams.
- Whether a charge can be billed at all for the intended period.
- Whether tier or slab logic is evaluated using the expected currency context.

When users say "the amount is wrong," the issue may be FX, billing-currency setup, or rate selection rather than the pricing formula itself.

## FX Precedence In Practice

FX normally follows a practical order of precedence:

1. Customer-specific FX override, when configured.
2. Standard/default group-level exchange-rate setup.
3. No conversion result if a required rate is still unavailable.

This matters because customer-specific FX is not just an optional note. If override logic is intentionally enabled for the billed hierarchy, users should expect that rate path to win over a generic default rate.

## Which Customer's FX Setup Usually Matters

In hierarchy-based billing, the most important FX context is usually the customer level that actually receives the invoice.

That means:

- Operational activity may happen at a child level.
- Billing may still roll up to a parent level.
- FX behavior may therefore follow the billed entity rather than the activity entity.

If users compare transaction-level activity currency with invoice-level currency without checking hierarchy rollup, the converted amount can look surprising even when the platform is behaving correctly.

## Customer-Specific FX Override

Customer-specific FX override is used when one billed hierarchy should follow its own manual or negotiated rate behavior instead of the general exchange-rate setup.

In practice, users should understand:

- FX override is generally a billed-entity control, not a casual line-level tweak.
- If override is enabled, the platform should not silently behave as though the default rate path was chosen for that same case.
- Missing or incomplete override data can block clean conversion instead of quietly using another rate source.

This is why FX override should be configured carefully and only where the business intent is clear.

## How The Effective Period Matters

FX conversion depends on the applicable period, not just the currency pair.

Users should confirm:

- Which billing month is being used.
- Whether the invoice posting period is relevant to the review.
- Whether the configured rate exists for that effective period.

The same currency pair can legitimately produce different outputs across different billing periods.

## Direct Pair Versus Reverse Pair Thinking

Sometimes users expect a rate only if the exact pair is configured in the same direction they are viewing it.

In practice, FX reasoning should allow for:

- Direct pair understanding: `USD -> INR`
- Reverse pair understanding: `INR -> USD`

If the business setup clearly supports one direction, users should still validate whether the effective rate logically supports the required conversion path before assuming the rate is missing.

## Billing Currency Versus Charge Currency

These two should not be treated as the same thing.

### Charge Currency

This is the currency in which the charge is calculated first.

### Billing Currency

This is the currency in which the billed customer is expected to see the invoice or finance result.

Practical impact:

- A charge can be correct in its own currency and still produce invoice confusion if the billing currency is different.
- A customer setup issue can make a correctly calculated charge look incorrect after conversion.

## FX In Tiered And Slab-Based Charges

FX can matter before the final invoice stage when pricing thresholds are evaluated in a different currency context.

This is especially important when:

- Tier thresholds are currency-based.
- Slab evaluation uses a different currency from the final charge currency.
- Users manually compare threshold behavior without accounting for conversion.

In those cases, the question is not only "what was the invoice rate?" but also "in which currency was the pricing threshold evaluated?"

## What Users Should Check Before Escalating An FX Issue

Before treating the issue as a platform defect, users should confirm:

- Charge currency
- Billing or invoice currency
- Effective billing period
- Whether customer-specific FX override exists
- Whether the issue is at charge level, threshold/slab level, or invoice total level
- Whether the comparison is against the same hierarchy level that actually receives the invoice

## FX Example With Customer Override

```text
Charge currency: USD
Charge amount: USD 1,000
Billed hierarchy: ACME Payments Group
Billing currency: INR

Default rate expectation: 82.50
Customer-specific override: 83.00

Converted invoice amount: INR 83,000

Reason:
The billed hierarchy uses its own override, so the generic default rate does not control this invoice.
```

## Oracle Or Finance Sync

Finalized invoices may be synced to Oracle or another finance system.

### Invoice Number

Required: Yes  
Meaning: Invoice identifier sent to finance/ERP.  
Example: `INV-2026-00015`

### Invoice Amount And Currency

Required: Yes  
Meaning: Final invoice amount and invoice currency.  
Example: `INR 81,000`

### Posting Date And Due Date

Required: Conditional  
Meaning: Dates used by finance or receivables process.  
Example: `Posting Date = 2026-04-01`, `Due Date = 2026-04-30`

### ERP Reference

Required: System-generated after successful sync  
Meaning: Reference returned by Oracle or finance system.  
Example: `ORA-12345`

## Common Mistakes

| Mistake | Impact | Fix |
|---|---|---|
| Uploading wrong event period | Charges calculate in the wrong period. | Confirm month/year before upload. |
| Uploading correct file under wrong schema | Validation or downstream charge logic fails. | Use the schema that matches actual column meaning. |
| Missing schema column | Validation fails. | Use the expected file template. |
| File passes validation but source field does not match charge config | Charge processing fails or amount is wrong. | Review charge source field and schema mapping. |
| Reprocessing without understanding prior output | Replacement or duplicate effect may confuse billing review. | Check existing file status and prior calculated charges first. |
| Using file-independent charge expectations on a file-driven charge | User assumes no upload is required when it is. | Confirm whether the charge type depends on file schema and source data. |
| Approving without checking formula | Incorrect amount may be invoiced. | Recalculate sample manually. |
| Mixing charges from different billing periods | Invoice creation fails or invoice meaning becomes unclear. | Keep one invoice batch to one billing period. |
| Selecting charges for wrong customer | Invoice recipient and total become wrong. | Filter by billing customer. |
| Assuming upload customer and invoice customer are always the same | Hierarchy rollup may send billing to a parent customer. | Check billing-enabled level and invoice owner. |
| Missing required invoice field | Invoice cannot be submitted or approved. | Complete configured fields. |
| Treating waiver like a free-text discount | Invoice may move into separate waiver approval or get rejected. | Use valid waiver amount, item, and reason. |
| Using overlapping grouping logic | Charges may land in unexpected invoice batches or remain outside the intended invoice run. | Keep grouping rules explicit and avoid ambiguous overlap. |
| Missing FX rate | Converted amount cannot be calculated. | Add effective rate for the period. |
| Assuming default FX should apply when customer override exists | Users compare against the wrong rate source. | Check whether billed hierarchy has customer-specific FX behavior. |
| Comparing charge currency and invoice currency without checking hierarchy rollup | Converted amount looks wrong even when billing setup is correct. | Confirm which entity actually receives the invoice. |
| Ignoring threshold/slab currency context | Tiered pricing may appear wrong before invoice conversion even though threshold logic is working as configured. | Check whether pricing thresholds were evaluated in a different currency context. |
| Sync before final approval | Invoice may not be eligible for finance sync. | Complete approval first. |
