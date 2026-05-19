---
title: Rules, Validations, States, and Conditions
doc_type: reference
domain: rules
related_domains: [customer, hierarchy, item_master, plan, charge, transaction_upload, invoice, credit_note, approval, oracle_sync]
keywords: [business rules, validation, workflow state, status, pending approval, condition, operator, duplicate transaction, soft delete, maker checker]
---

# Rules, Validations, States, and Conditions

This page captures cross-cutting rules that affect many billing workflows. Use it when a user asks why an action is blocked, what a status means, why a record is pending, or how conditions affect calculation.

## Business Rules

### Customer And Hierarchy Rules

- Customer hierarchy must follow the configured parent-child structure.
- Each customer/entity belongs to a defined hierarchy level.
- Billing configurations may inherit from parent entities unless explicitly overridden.
- Overrides should be used only at permitted hierarchy levels.
- Customer, plan, and charge validity periods should be aligned.

### Charge Configuration Rules

- Every charge must link to a customer, plan/contract, and item master.
- A valid start date is mandatory; an end date may be optional.
- Pricing type determines which pricing fields are required.
- Recurring charges require cadence, step, and end-condition information.
- Overlapping active charges for the same customer, plan, item, period, and condition can create duplicate billing risk.

### Pricing And Calculation Rules

- Charges are calculated from configured pricing rules, eligible source data, cadence, and conditions.
- Minimum commitments and maximum caps should follow the configured commercial rule.
- Tiered pricing tiers should not overlap.
- Tier behavior should be clear because incremental and all-volume tiering can produce different results.
- FX precedence is usually customer-specific rate, then platform/default rate, then fallback rate if configured.
- Historical FX rates should be preserved for audit and reconciliation.

### Transaction Processing Rules

- Supported upload formats may include CSV, XLS, and XLSX depending on tenant setup.
- Uploaded files must match the selected file schema.
- Duplicate transactions should be identified and handled before billing.
- Invalid records should be flagged for correction.
- Reprocessing should preserve earlier versions for audit.
- File deletion should preserve audit history and may require approval.

### Approval And Audit Rules

- Only approved calculated charges should be eligible for invoice generation.
- Rejected charges usually need correction and recalculation or resubmission.
- Maker-checker separation should keep creators and approvers separate for financial changes.
- Financial and configuration changes should preserve before/after values where available.
- Approvals should include a clear reason, evidence, or supporting context when financial impact is material.

### Invoice And Credit Rules

- Invoices should include approved calculated charges for the correct customer and period.
- Charges are grouped using invoice grouping rules or selected manually where supported.
- Orphaned charges should be resolved before relying on invoice totals.
- Draft or pending invoices may be editable; finalized invoices are normally locked.
- Credit notes require approval and should remain traceable to an invoice, charge, or standalone business reason.

## Validation Checks

### Customer Validations

| Validation | Why it exists | How to fix |
|---|---|---|
| Required basic fields | Customer needs enough identity data to be used in billing. | Enter name, type, industry, hierarchy level, and valid-from date. |
| Valid hierarchy | A child customer must belong under a valid parent. | Select the correct parent and hierarchy level. |
| Valid dates | Customer should be active before related plans or charges start. | Align customer, plan, and charge dates. |
| Tax and billing details | Invoice and finance processes need correct legal context. | Add tax ID, billing address, currency, and payment terms where required. |

### Item Master Validations

| Validation | Why it exists | How to fix |
|---|---|---|
| Required item fields | Charges need a clear item to reference. | Enter item name, type/category, and required finance/tax fields. |
| Non-negative prices | Reference price fields should not be negative. | Enter zero or positive values. |
| Active item status | Inactive or rejected items should not be used for new charges. | Use an active item or submit the item for approval. |

### Plan Validations

| Validation | Why it exists | How to fix |
|---|---|---|
| Customer required | Plan must belong to a customer. | Select an active customer. |
| Valid date range | Plan end should not be before plan start. | Correct valid-from and valid-to dates. |
| Required metadata | Some commercial plan attributes are needed for downstream setup. | Complete configured plan metadata. |
| Approval state | Pending or rejected plans may not be usable. | Wait for approval or correct and resubmit. |

### Charge Validations

| Validation | Why it exists | How to fix |
|---|---|---|
| Customer, plan, and item required | Charge must have commercial and invoice context. | Select all three before submitting. |
| Valid charge dates | Charge should fit the intended plan/customer period. | Align valid-from and valid-to dates. |
| Pricing fields required by type | Each charge type needs different values. | Complete amount, rate, tier, expression, or source fields. |
| Recurring cadence fields | Recurring charges need schedule details. | Enter cadence, step, and end condition. |
| Conditions must reference valid fields | Charge filters must match uploaded data/schema. | Choose valid source fields and values. |
| No conflicting setup | Overlapping charges can double bill. | Review existing active charges before creating a new one. |

### Upload Validations

| Validation | Why it exists | How to fix |
|---|---|---|
| File schema match | Platform needs known columns to process data. | Use the correct template/schema. |
| Event month and year required | Charges must map to a billing period. | Select the correct period. |
| Required columns and values | Charge logic may depend on specific fields. | Fill missing headers or values. |
| Data type checks | Amounts, dates, and IDs must be readable. | Correct formatting in the file. |
| Duplicate or invalid records | Prevents duplicate or incorrect billing. | Remove duplicates and fix invalid rows. |

### Invoice And Sync Validations

| Validation | Why it exists | How to fix |
|---|---|---|
| Approved charges only | Invoices should include reviewed charges. | Approve charges before invoice generation. |
| Required invoice fields | Finance needs complete invoice metadata. | Fill due date, posting date, invoice number, and configured fields. |
| Orphaned charge resolution | Ungrouped charges may not map to an invoice rule. | Resolve grouping or manually select charges. |
| Waiver amount validity | Waivers should be positive and traceable. | Enter positive waiver amount and clear waiver name. |
| Finalized invoice required for sync | Draft or rejected invoices should not be posted. | Complete invoice approval. |
| Customer accounting details | ERP or finance system needs account mapping. | Correct customer/account data. |

## Workflow States

Workflow states tell users where an object is in the billing lifecycle and what action may be needed next.

### Setup States

| State | Meaning | User action |
|---|---|---|
| active | Available for normal billing use. | Use in downstream setup. |
| inactive | Not available for new billing use. | Reactivate or create a replacement if needed. |
| draft | Saved but not finalized or approved. | Complete and submit when ready. |
| pending_approval | Waiting for approval. | Approver must approve or reject. |
| rejected | Approval was rejected. | Review reason, correct, and resubmit if appropriate. |

### Transaction File States

| State | Meaning | User action |
|---|---|---|
| initiated | File upload record has been created. | Complete upload. |
| uploaded | File has been uploaded. | Wait for approval or processing. |
| pending_approval | File is waiting for approval before processing. | Approver must approve or reject. |
| approval_accepted | File upload approval succeeded. | Processing can continue. |
| approval_rejected | File upload approval was rejected. | Correct and upload again if needed. |
| header_validation_success | File headers matched expected schema. | Wait for transformation/calculation. |
| header_validation_failed | File headers did not match expected schema. | Fix file columns or select correct schema. |
| transformation_in_progress | File data is being transformed. | Wait. |
| transformation_success | File data transformation completed. | Wait for charge calculation. |
| transformation_failed | File transformation failed. | Review error details and fix file/source data. |
| charge_calculations_pending | File is ready for charge calculation. | Wait or trigger processing if applicable. |
| charge_processing | Charges are being calculated. | Wait. |
| charges_processed | Charges were calculated from the file. | Review calculated charges. |
| charge_processing_failed | Charge calculation failed. | Review errors and reprocess after correction. |
| blocked | File cannot continue due to dependency or validation issue. | Resolve dependency or contact support. |
| deleted | File was removed from active use but retained for audit. | Upload or reprocess replacement if needed. |

### Calculated Charge States

These states are for calculated billing amounts, not for charge configuration setup. A charge configuration can be approved and active while a calculated charge for a specific period is still draft, pending approval, rejected, or invoiced.

| State | Meaning | User action |
|---|---|---|
| draft | Charge was calculated but not yet submitted or processed for approval. | Review or trigger approval path. |
| created | Charge exists and is ready for the next workflow step. | Review status and continue. |
| pending_approval | Calculated charge amount is waiting for approval. | Approver must approve or reject. |
| approved | Calculated charge amount is approved and eligible for invoicing. | Include in invoice generation. |
| rejected | Calculated charge amount was rejected. | Correct input/configuration and recalculate if needed. |
| rejected_partially | Part of a grouped approval flow was rejected. | Review rejected lines and continue with valid lines if allowed. |
| pending_invoice_approval | Charge has been selected into an invoice awaiting approval. | Wait for invoice approval. |
| invoiced | Charge has been included in an approved/final invoice. | Use adjustment or credit process if correction is needed. |
| invoice_rejected | Invoice approval was rejected, returning charge for correction or reinvoicing. | Review invoice rejection reason. |

Adhoc / pending-input note: before amount entry, the charge appears under `Pending Charges` with a pending calculation reason. After `Add` is used to submit the amount, the platform creates a draft calculated charge for approval. If `Reprocess Reject` is used for correction, the period can return to pending input so the user can enter the corrected amount.

### Invoice States

| State | Meaning | User action |
|---|---|---|
| pending_invoice_approval | Invoice batch has been created and is waiting for approval. | Approver must approve or reject. |
| pending_waiver_approval | A waiver on the invoice is waiting for approval. | Approver must approve or reject waiver. |
| rejected | Invoice approval was rejected. | Correct invoice fields or charge selection and resubmit. |
| invoiced | Invoice was approved/finalized. | Sync/export to downstream finance systems if applicable. |

### Credit Note States

| State | Meaning | User action |
|---|---|---|
| pending | Credit note creation request is waiting for approval. | Approver must approve or reject from `Billing > Approvals > Credit Notes`. |
| approved | Adjustment approval was accepted. | Check Billing Calculations for the generated negative credit-note calculated charge. |
| rejected | Adjustment was rejected. | Correct and resubmit if appropriate. |
| open | Approved adjustment remains open. | Monitor until consumed or closed. |
| closed | Adjustment has been fully handled. | No further action. |

Credit notes can also create calculated charge states. After credit note approval, the generated row can appear in Billing Calculations as a `Credit Note` row with negative amount and `Draft` status until calculated-charge approval is completed.

## Condition Operators

Conditions decide which uploaded records or attributes are eligible for a charge. A small condition mistake can exclude valid records or include records that should not be billed.

| Operator | Meaning | Example | Billing use |
|---|---|---|---|
| Equals | Field exactly matches one value. | `transaction_status Equals SUCCESS` | Bill only successful transactions. |
| Not Equals | Field does not match one value. | `transaction_status Not Equals FAILED` | Exclude failed records. |
| In | Field is one of several allowed values. | `payment_method In [UPI, CARD]` | Bill selected payment methods. |
| Is Null | Field is empty or not present. | `settlement_id Is Null` | Find unsettled or unmapped records. |
| Is Not Null | Field has a value. | `transaction_id Is Not Null` | Exclude incomplete records. |
| Like | Field matches a text pattern. | `merchant_name Like ACME%` | Include names with a known prefix. |

### Condition Example

```text
Bill successful UPI transactions:
transaction_status Equals SUCCESS
payment_method Equals UPI
```

```text
Exclude failed or reversed transactions:
transaction_status Not Equals FAILED
transaction_status Not Equals REVERSED
```

### Common Condition Mistakes

| Mistake | Result | What to do |
|---|---|---|
| Using different casing than source data | Records may not match. | Check actual uploaded values. |
| Combining too many filters | Valid records may be excluded. | Test with a small sample. |
| Filtering on a missing column | Charge may stay pending or calculate zero. | Confirm file schema and uploaded headers. |
| Missing exclusion for failed/refunded records | Records that should not be billed may be included. | Add explicit conditions. |
