---
title: Troubleshooting and Examples
doc_type: troubleshooting_example
domain: troubleshooting
related_domains: [charge, transaction_upload, invoice, approval, fx, oracle_sync, credit_note, reconciliation]
keywords: [pending charge, failed upload, orphaned charge, approval stuck, invoice mismatch, FX issue, oracle sync failure, examples]
---

# Troubleshooting and Examples

Use this page for issue-style user questions and concrete billing examples.

## Pending Charge

Pending usually means a charge or calculated charge is waiting for required data, user input, processing, or approval before it can move forward.

### Common Causes

| Cause | What to check |
|---|---|
| Source file not processed | Confirm upload reached successful transformation or charge processing stage. |
| Configuration approval pending | Check whether the customer, item, plan, or charge setup is still waiting for approval. |
| File approval pending | Check whether the uploaded file is waiting in the Transactions Upload pending approval queue. |
| Calculated charge approval pending | Check whether the amount is waiting in Billing Calculations pending approval. |
| Invoice approval pending | Check whether the charge has already moved into an invoice batch waiting for invoice approval. |
| Pending input charge | Confirm whether a user must provide amount/input before calculation completes. |
| Wrong adhoc amount entered | Check whether `Reprocess Reject` was used to send the period back to Pending Charges for corrected input. |
| Conditions exclude records | Test conditions against source transactions. |
| Cadence period not reached | Confirm calculation point and billing period. |
| Manual charge entered amount differs from billed amount | Check partner-level max amount cap, waiver, FX, invoice status, and whether the charge was approved. |

### Safe Next Actions

1. Check charge status.
2. Check source file status.
3. Check required input.
4. Check conditions and selected attributes.
5. Check the correct approval queue: configuration, file upload, calculated charge, invoice, waiver, or credit note.
6. Check whether the charge is already invoiced, rejected, or outside the selected period.

### Diagnostic Flow

Use this order when a user says "my charge is pending" or "the charge did not move ahead":

1. Identify whether the charge is file-driven, file-independent, expression/composite, or pending input.
2. If file-driven, check whether the file reached `charges_processed` for the same event month/year.
3. If pending input, ask whether the required manual amount has been entered and submitted.
4. If expression/composite, check whether referenced child charges calculated successfully.
5. Check approval state and approval stage: pending approval means the next action is review, not recalculation.
6. Check invoice state: already invoiced charges should not be expected in normal charge-review queues.

For adhoc / pending input charges:

- If the amount field was disabled during charge creation, that is expected.
- Go to `Billing Calculations > Pending Charges` and use `Add` to enter the amount for the billing period.
- If the amount was entered incorrectly, use `Reprocess Reject` with a clear correction comment, then add the corrected amount again from `Pending Charges`.

Useful answer pattern:

```text
This looks pending because one dependency is not complete yet.
The next thing to check is: source file status / pending input / approval queue / child charge status.
```

## Failed Upload

Upload failures usually happen during header validation, row validation, transformation, or charge processing.

| Symptom | Likely cause | Fix |
|---|---|---|
| Header validation failed | Missing, renamed, or extra columns. | Use the expected schema/template. |
| Invalid row values | Bad date, currency, amount, or status values. | Correct rows and re-upload/reprocess. |
| Transformation failed | Source values do not match expected mapping. | Review schema and field mapping. |
| Charge processing failed | Charge config, condition, or source field issue. | Review charge setup and source attributes. |

Example:

```text
Expected column: transaction_status
Uploaded column: status
Result: header validation failure
Fix: rename status to transaction_status or update schema if appropriate.
```

### Diagnostic Flow

Use this order when a user says an upload failed:

1. Check whether the failure happened at header validation, row validation, transformation, or charge processing.
2. If header validation failed, compare uploaded column names against the selected schema.
3. If row validation failed, check date, amount, currency, status, and required identifier formats.
4. If transformation failed, check whether source values can be mapped into platform fields.
5. If charge processing failed after transformation, check charge config, source attribute, conditions, and pricing type.

Important distinction:

- Upload success does not guarantee charge success.
- A file can be structurally valid but still fail charge processing if the charge expects a missing source field or incompatible condition.

## Orphaned Charge

An orphaned charge is an approved or calculated charge that does not match an invoice grouping rule or cannot be placed into the expected invoice batch.

### Common Causes

| Cause | What to check |
|---|---|
| Missing grouping rule | Rule does not include this charge/item/customer. |
| Wrong billing customer | Charge belongs to a customer not covered by the invoice group. |
| Inactive rule | Rule exists but is not active. |
| Period mismatch | Charge period does not match invoice period. |
| Overlapping rules | Grouping condition or rule coverage is unclear. |

### Resolution Options

- Update or activate grouping rule.
- Correct billing customer or hierarchy setup.
- Manually include eligible charge if supported.
- Recalculate or re-approve if configuration changed.
- Review invoice period and filters.

### Diagnostic Flow

Use this order when a user says an approved charge is not appearing in invoice generation:

1. Confirm the charge is approved, not draft, pending, rejected, or already invoiced.
2. Confirm the charge billing period matches the invoice run period.
3. Confirm the billed customer, not only the activity customer.
4. Confirm whether invoice generation is grouped or ungrouped.
5. If grouped, check whether the grouping rule covers the charge, item master, billing customer, and period.
6. If ungrouped, check whether the charge is eligible for manual selection.

Common hierarchy issue:

```text
Activity may be recorded under ACME Bengaluru Merchant.
Invoice may still be expected under ACME Payments India Pvt Ltd.
If the user filters by merchant while the invoice run is at customer level, the charge can look missing.
```

## Approval Stuck

Approval may appear stuck when the approver does not have access, maker-checker separation blocks approval, required information is missing, or the request is waiting in the wrong queue.

The number of approval levels is configurable. A request may need more than one approval decision before the object becomes active, processed, approved, or invoiced.

Check:

- Request type and status.
- Assigned approver or approval group.
- Maker and approver are different users where required.
- Remaining approval levels, if multi-level approval is configured.
- Required attachments or reasons are present.
- User role and customer/tenant scope.

### Diagnostic Flow

Use this order when a user says an approval is stuck:

1. Identify the object type: customer, item master, plan, charge configuration, file action, calculated charge, invoice, waiver, or credit note.
2. Check whether the request is actually pending approval or already rejected/approved.
3. Confirm the approver has access to the correct tenant, customer, and request type.
4. Check maker-checker separation: the creator may not be allowed to approve the same request.
5. Check whether additional approval levels are still pending.
6. Check whether required evidence, reason, invoice fields, waiver reason, or correction details are missing.
7. If rejected, ask for the rejection reason before suggesting resubmission.

Useful answer pattern:

```text
This is not necessarily a calculation issue. The object is waiting for approval action or correction.
Check the approval stage, assigned approver, maker-checker rule, remaining approval levels, and rejection or missing-information reason.
```

## Invoice Mismatch

Invoice total can differ from expectation because not all charges are eligible or because adjustments are included.

Check:

- Approved charges included in invoice.
- Rejected, pending, orphaned, or already-invoiced charges.
- Waivers or credit adjustments.
- FX conversion rate and effective period.
- Invoice grouping rule.
- Billing period and customer filters.

### Diagnostic Flow

Use this order when a user says "invoice amount is wrong":

1. Start from invoice detail lines, not summary reports.
2. Confirm every included charge line and amount.
3. Check whether any approved charge was excluded because of customer, period, grouping, or already-invoiced state.
4. Check whether waiver, credit note, or retrospective correction changes the net interpretation.
5. Check FX conversion if charge currency and invoice currency differ.
6. Check hierarchy rollup: activity-level totals may not match parent-level invoice totals.
7. Compare using the same billing period and same workflow status.

Useful answer pattern:

```text
The mismatch can come from line selection, waiver/credit adjustment, FX, or hierarchy rollup.
Before recalculating, compare invoice detail lines against approved charges for the same billed customer and period.
```

## Charge Calculated As Zero Or Lower Than Expected

A charge can calculate as zero or lower than expected even when the charge setup looks active.

| Cause | What to check |
|---|---|
| Conditions exclude records | Test whether source rows actually match the configured filters. |
| Wrong source attribute | Confirm the charge reads the intended count or amount field. |
| Wrong event period | Confirm uploaded data belongs to the billing period being calculated. |
| Tier cycle already consumed differently | Check prior consumption in the same tier cycle. |
| Min/max, max cap, waiver, or FX applied | Separate base calculation from modifiers. |
| Missing child charge in expression | Confirm dependent charges exist and calculated successfully. |

Diagnostic flow:

1. Identify the pricing type.
2. Recreate the base calculation from source quantity or amount.
3. Apply conditions explicitly.
4. Apply pricing formula.
5. Then check modifiers: escalation, min/max, max charge cap, FX, waiver, or credit note.

Useful answer pattern:

```text
The first thing to isolate is whether the base quantity/amount is correct.
If the base is wrong, check source data and conditions.
If the base is right, check pricing modifiers such as tiers, caps, FX, and waivers.
```

## FX Issue

FX problems usually come from missing rate, reversed currency pair, wrong effective period, or unintended customer override.

Example:

```text
Charge amount: USD 1,000
Expected invoice currency: INR
Correct USD to INR rate: 83
Expected converted amount: INR 83,000
```

Check source currency, target currency, effective period, customer override, and rounding expectations.

### Diagnostic Flow

Use this order when a user says FX is wrong:

1. Confirm charge currency.
2. Confirm billing or invoice currency.
3. Confirm effective billing period.
4. Check whether customer-specific FX override exists for the billed hierarchy.
5. Check whether the user is comparing against default rate while override is active.
6. Check whether tier/slab thresholds were evaluated in a different currency context.
7. Confirm whether the rate direction is direct or reverse.

Useful answer pattern:

```text
This may not be a pricing formula issue.
The amount can change because the billed hierarchy uses a customer-specific FX override or because slab thresholds were evaluated in another currency.
```

## Oracle Sync Failure

Oracle or finance sync can fail when the invoice is not finalized, customer/accounting details are missing, required invoice fields are absent, or the external system rejects the payload.

Check:

- Invoice is finalized or eligible for sync.
- Invoice number, amount, currency, posting date, and due date are present.
- Customer accounting mapping exists.
- Invoice has not already synced successfully.
- External error message or returned reference.

### Diagnostic Flow

Use this order when a user says sync failed:

1. Confirm invoice is finalized or otherwise eligible for finance sync.
2. Confirm invoice number, amount, currency, posting date, due date, and required dynamic fields are present.
3. Confirm customer/accounting mapping exists.
4. Confirm item master/accounting classification is available for invoice lines.
5. Check whether the invoice already synced and has a returned finance reference.
6. Use the external rejection message to decide whether the issue is invoice data, customer data, accounting mapping, or downstream system validation.

Useful answer pattern:

```text
Sync failures usually happen after billing is correct but finance-facing data is incomplete or rejected.
Check invoice finalization, required fields, customer/accounting mapping, and returned finance error.
```

## Example: Customer Setup

```text
Customer Name: ACME Payments India Pvt Ltd
Customer Type: Business
Industry: Payments
Hierarchy Level: Customer
Parent Customer: ACME Payments Group
Valid From: 2026-04-01
Billing Currency: INR
Payment Terms: Net 30
Tax Type: GSTIN
Tax ID: 29ACMEP1234F1Z5
Custom Attribute: Region = South
```

## Example: Unit Amount Charge

```text
Charge: Successful Transaction Fee
Condition: transaction_status = SUCCESS
Successful transactions in March 2026: 12,000
Unit rate: INR 3
Calculated charge: 12,000 x 3 = INR 36,000
```

## Example: Tiered Pricing

```text
0 - 10,000 transactions: INR 3 each
10,001 - 50,000 transactions: INR 2.5 each
Volume: 12,000 transactions

Incremental result:
10,000 x 3 = INR 30,000
2,000 x 2.5 = INR 5,000
Total = INR 35,000
```

## Example: Invoice With Waiver

```text
Platform Fee = INR 50,000
Successful Transaction Fee = INR 36,000
Subtotal = INR 86,000
Waiver = INR 5,000
Invoice Total = INR 81,000
```

## Example: Credit Note

```text
Credit Note Name: March Transaction Fee Credit
Customer: ACME Payments India Pvt Ltd
Item Master: Transaction Processing Fee
Amount: INR 5,000
Adjustment Date: 2026-04-30
Reason: Duplicate billing correction
Status: pending
```
