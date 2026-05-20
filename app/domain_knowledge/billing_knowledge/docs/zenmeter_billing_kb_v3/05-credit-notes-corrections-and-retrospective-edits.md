---
title: Credit Notes, Corrections, and Retrospective Edits
doc_type: workflow_reference
domain: credit_note
related_domains: [invoice, charge, retrospective_edit, waiver, approval, reconciliation]
keywords: [credit note, adjustment, customer credit, correction, retrospective, backdated, waiver, refund, invoice correction]
---

# Credit Notes, Corrections, and Retrospective Edits

Credit notes and retrospective edits are used when an approved, billable, or invoiced amount needs correction while preserving audit history.

## Credit Note

A credit note is a customer credit adjustment. It can reduce, correct, or offset billing amounts depending on the supported finance process.

### When A Credit Note Is The Right Tool

Use a credit note when:

- The customer should receive a reduction after billing review.
- The original charge or invoice should remain visible for audit history.
- The issue is commercial or financial correction, not only operational data cleanup.
- The amount should move through approval instead of silent direct editing.

In practice, a credit note is better than editing a finalized invoice or overwriting a historical charge because it preserves the correction trail.

### Credit Note Name

Required: Yes  
Meaning: Name of the adjustment.  
Billing impact: Helps users and approvers identify the credit.  
Example: `ACME April Transaction Fee Credit`

### Source Type

Required: System-controlled for the UI flow  
Meaning: Credit category. In the current credit note UI, users create a customer credit adjustment through `Billing > Credit Notes`; the classification is handled behind the screen.  
Billing impact: Determines adjustment classification for approval and calculated-charge generation.  
Example: customer credit adjustment

### Source Reference

Required: Optional  
Meaning: Related invoice, charge, ticket, or business reference.  
Billing impact: Helps reconciliation and approval context.  
Example: `INV-2026-00015`

### Customer

Required: Yes  
Meaning: Customer receiving the credit.  
Billing impact: Determines whose balance or billing context is adjusted.  
Example: `ACME Payments Group`

### Item Master

Required: Yes  
Meaning: Item used to classify the credit.  
Billing impact: Controls adjustment line meaning and finance classification.  
Example: `UPI Transaction Processing`

### Amount

Required: Yes  
Meaning: Credit amount entered by the user as a positive value.  
Billing impact: Defines the value of the adjustment. After approval, the platform creates a negative calculated charge for billing calculations.  
Example: enter `INR 200`; Billing Calculations shows `-INR 200.00`

### Currency

Required: Yes  
Meaning: Currency of the credit.  
Billing impact: Should align with the credit context or invoice currency.  
Example: `INR`

### Issue Date / Adjustment Date

Required: Yes  
Meaning: Date the credit should apply.  
Billing impact: Helps reporting, approval, and settlement timing.  
Example: `01/05/2026`

### Reason And Description

Required: Reason is expected for approval context; description is optional in the UI.  
Meaning: Business explanation for approvers.  
Billing impact: Reduces approval rejection and improves auditability.  
Example: `Duplicate transaction billing identified during April 2026 invoice review.`

## What A Credit Note Actually Does

A credit note is not only a bookkeeping remark. It changes downstream billing interpretation by:

- Creating a controlled customer-level reduction.
- Preserving the original billed history instead of replacing it.
- Creating an approval event that finance and billing users can trace.
- Creating a negative billing effect rather than a positive charge.
- Creating a calculated charge row with credit-note type after the credit note creation request is approved.

Users should think of it as a formal correction object, not a free-form comment on an invoice.

## Credit Note Lifecycle In Practice

### pending

The credit note has been submitted and is waiting for approval.  
What it means for the user: the correction has not yet taken effect in billing operations.

### approved

The credit note approval decision is accepted.  
What it means for the user: the correction is accepted as valid and can move into downstream billing handling. In the recorded UI flow, an approved credit note creates a draft negative row in Billing Calculations.

### rejected

The credit note request was not accepted.  
What it means for the user: reason, amount, customer, supporting evidence, or correction method should be reviewed before resubmission.

### open

The credit note is approved and active for downstream billing use.  
What it means for the user: the correction is now live and should be included in reconciliation understanding.

### closed

The credit note has completed its operational use.  
What it means for the user: the note remains part of the audit history, but users should normally not expect to change it further.

## Create Credit Note Workflow

1. Confirm customer, item master, amount, currency, and adjustment date.
2. Open `Billing > Credit Notes` and click `+ Add a Credit Note`.
3. Enter name, customer, item master, issue date, amount, currency, and reason.
4. Add description if useful.
5. Save the credit note.
6. Approve the credit note creation request from `Billing > Approvals > Credit Notes`.
7. Go to `Billing > Billing Calculations` for the issue-date month and approve the generated negative calculated charge.
8. Track status until approved, rejected, open, or closed depending on settlement flow.

Visible fields in the `Add a Credit Note` screen:

| Field | Required | What it means | Example |
|---|---|---|---|
| Name | Yes | User-facing credit note name. | `ACME April Transaction Fee Credit` |
| Select Customer | Yes | Customer or hierarchy entity receiving the credit. | `ACME Payments Group` |
| Select Item master | Yes | Item master used for finance classification and invoice context. | `UPI Transaction Processing` |
| Issue Date | Yes | Date/month where the credit should apply. | `01/05/2026` |
| Credit Note Amount | Yes | Positive credit value entered in the form. | `200` |
| Currency | Yes | Currency of the credit note. | `INR` |
| Reason | Yes | Business explanation for approval and audit trail. | `Duplicate transaction billing identified during April 2026 invoice review.` |
| Add description | Optional | Additional detail or support context. | `Credit issued to reverse excess UPI transaction processing fee.` |

## What Approvers Usually Need To See

Credit notes are more likely to move smoothly when the request answers these questions clearly:

- What exactly went wrong?
- Which customer should receive the correction?
- Which invoice, charge, or billing period does the correction refer to?
- Why is the credit amount appropriate?
- Why is a credit note better than recalculation or waiver in this case?

If the request cannot answer these questions, approval may be delayed or rejected even when the amount itself is small.

## Credit Note Example

```text
Credit Note Name: ACME April Transaction Fee Credit
Customer: ACME Payments Group
Item Master: UPI Transaction Processing
Amount entered on credit note: INR 200
Issue Date: 01/05/2026
Reason: Duplicate transaction billing identified during April 2026 invoice review.
Description: Credit issued to reverse the excess UPI transaction processing fee billed to ACME Payments Group.
Status: pending

After credit note creation approval:
Billing Calculations month: May 2026
Generated calculated charge type: Credit Note
Calculated charge amount: -INR 200.00
Initial calculated charge status: Draft
Calculation detail: apply credit note amount as a negative credit adjustment
```

## Retrospective Edits

Retrospective edits correct historical billing configuration or calculated amounts without overwriting audit history.

Use retrospective correction when:

- Pricing was wrong for a prior period.
- Source transaction data was wrong after calculation.
- A charge was already approved or invoiced.
- FX, customer setup, or invoice metadata caused a previous-period issue.
- Finance needs a clear audit trail for the correction.

## Credit Note Versus Retrospective Correction

These two are related but not interchangeable.

### Credit Note

Best when:

- The customer should receive a clear downward adjustment.
- The original billed record should stay intact.
- Finance wants an explicit credit object for traceability.

### Retrospective Correction

Best when:

- The original pricing logic for a past period was wrong.
- The correction should be calculated from historical activity rather than entered as a simple lump-sum credit.
- Tier, percentage, unit, or flat retrospective logic should determine the corrected amount.

### Practical Difference

A credit note usually answers:

- "How much should we reduce?"

A retrospective correction usually answers:

- "What should the historical charge have been if the correct logic had applied then?"

## When Recalculation Is Better Than A Credit Note

Use recalculation or source correction first when:

- The charge is not yet invoiced.
- The source file or calculation setup is still safely correctable.
- The issue is operational processing rather than financial settlement.

Once a historical amount is already part of formal billing review or invoicing, credit note or retrospective correction is usually safer than silent recomputation.

## Retrospective Charge Behavior In Practice

Retrospective charges are a specific kind of backdated correction. They are not just a manual override field.

They are most useful when:

- A historical pricing model should be reapplied to prior-period activity.
- The correction depends on cumulative usage or amount bands.
- The result should come from a defined pricing structure rather than a flat manual credit.

In practice, retrospective charging often depends on:

- A transaction attribute being measured.
- A defined retrospective pricing model.
- A cycle or grouping context for the historical period being corrected.
- Start and end boundaries for the retrospective evaluation window.

Users should treat retrospective charges as calculated corrections, not as generic note-based adjustments.

## How Retrospective Pricing Differs From Normal Tiering

In normal ongoing pricing, users often think in terms of "what rate applies to the new activity now?"

In retrospective pricing, the platform is effectively re-evaluating historical cumulative activity and then deriving the correction required for the current adjustment step.

This matters because:

- The correction amount may not equal a simple manual difference guessed by the user.
- Tier movement in an earlier period can change the final correction amount.
- The correction may depend on prior billed amounts already considered in the retrospective cycle.

If the issue is tier-driven or cumulative, retrospective logic is usually more defensible than manually approximating the correction.

## Correction Decision Guide

| Situation | Recommended action |
|---|---|
| Charge not yet invoiced and source data was wrong | Correct source/configuration and recalculate if supported. |
| Charge already invoiced and customer needs reduction | Use credit note or adjustment flow. |
| Pricing rule was wrong for a past period | Create corrected version or retrospective charge where supported. |
| Only invoice metadata was wrong | Correct invoice field data if invoice state allows it. |
| Prior approved amount needs audit trail | Submit adjustment with clear reason and approval. |

## Choosing Between Credit Note, Waiver, And Retrospective Correction

### Use Credit Note When

- The correction should remain explicitly visible as a customer credit.
- The issue is already part of historical billing review.
- The team wants a direct reduction with strong traceability.

### Use Waiver When

- The reduction is part of invoice preparation rather than post-billing correction.
- The adjustment should happen at invoice level before finalization.

### Use Retrospective Correction When

- The amount should be recalculated from historical logic rather than manually entered.
- Tiering, percentage, or cumulative behavior changes the correction amount.

## Retrospective Example

```text
Issue: March 2026 transaction fee used INR 3.00 but contract says INR 2.80.
Original successful transactions: 12,000
Original amount: 12,000 x 3.00 = INR 36,000
Correct amount: 12,000 x 2.80 = INR 33,600
Required correction: INR 2,400 credit
Recommended action: create credit note or approved retrospective adjustment
```

## Common Mistakes

| Mistake | Impact | Fix |
|---|---|---|
| Credit amount is zero or negative | Credit may be rejected. | Enter a positive amount. |
| Expecting the positive credit note amount to stay positive in Billing Calculations | User may think the amount is wrong. | The form amount is positive, but the generated calculated charge is negative because it reduces billing. |
| Using a credit note for an issue that should have been recalculated before invoicing | Billing history becomes harder to explain. | Use source/configuration correction first when the charge is still not invoiced. |
| Wrong customer credited | Adjustment affects wrong account. | Confirm customer before submission. |
| Using a vague source reference | Reviewers cannot connect the correction to the original billing issue. | Link invoice, charge, or business reference clearly. |
| Missing reason or evidence | Approval may be rejected. | Add clear description and reference. |
| Editing locked invoice directly | Audit trail may be broken or edit may be blocked. | Use credit/adjustment flow. |
| Double correction | Same issue may be corrected twice. | Check existing adjustments first. |
| Treating retrospective correction as a generic backdate flag | Amount may be set up using the wrong correction method. | Use retrospective only when historical pricing logic should be reapplied. |
