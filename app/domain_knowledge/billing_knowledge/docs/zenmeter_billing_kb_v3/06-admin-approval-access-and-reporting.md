---
title: Admin, Approval, Access, and Reporting
doc_type: admin_reference
domain: admin
related_domains: [approval, access, reports, invoice_fields, invoice_grouping, fx, audit]
keywords: [admin, approval dashboard, role, permission, access, SOX, audit, invoice fields, grouping rules, reports]
---

# Admin, Approval, Access, and Reporting

Admin and control features affect billing behavior, approvals, audit quality, invoices, reports, and user access.

## Approval Dashboard

The approval dashboard helps approvers review pending changes, compare before/after values, approve valid requests, reject incorrect requests, and maintain an audit trail.

Approval levels are configurable. A tenant may require one approver, multiple approvers, or direct application for selected actions. Users should therefore check the current object's status and assigned approval queue instead of assuming every request has the same number of approval steps.

### What Approval Is Meant To Control

Approval is used to slow down changes that can affect customer billing, invoice accuracy, or audit posture.

In practice, approval usually protects:

- Commercial setup changes such as customer, item, plan, and charge updates.
- Operational actions such as upload approval, reprocessing, or charge rejection.
- Financial actions such as invoice creation, waiver handling, and credit-note correction.

Users should treat approval as a control point for billing impact, not only a formal checkbox.

### What Appears In Approval

| Request type | Example |
|---|---|
| Customer changes | Create customer, edit billing details, deactivate customer |
| Item master changes | Create item, update item, deactivate item |
| Plan changes | Create plan, update description/attachments, deactivate plan |
| Charge changes | Create charge, update charge, delete charge, reject pending charge |
| File actions | Upload approval, delete file, reprocess file |
| Calculated charges | Manual charge approval, calculated charge approval/rejection |
| Invoice actions | Create invoice, approve invoice, approve waiver |
| Credit notes | Create or update credit note |

### Approval Gates By Lifecycle Stage

The same word "approval" appears in multiple parts of billing, but each approval gate controls a different object.

| Approval gate | Object being approved | What it does not mean |
|---|---|---|
| Configuration approval | Customer, item master, plan, or charge setup create/edit/delete. | It does not approve any future calculated billing amount. |
| File approval | Uploaded transaction, usage, FX, or report file. | It does not approve charge amounts created from the file. |
| Calculated charge approval | Billing calculation output or manual calculated charge amount. | It does not finalize an invoice. |
| Invoice approval | Invoice batch created from approved charges. | It does not change the original charge configuration. |
| Waiver or credit approval | Invoice waiver, credit note, or correction. | It does not necessarily recalculate the original charge. |

Practical sequence:

```text
Configuration approval
-> file upload approval where file data is needed
-> calculated charge approval
-> invoice creation
-> invoice approval
-> invoice becomes invoiced
```

### When Users Should Expect Approval

Users should expect approval especially when the action:

- Can change what a customer is billed.
- Can change which entity receives the invoice.
- Can create, reduce, or reject financial amounts.
- Can affect audit history or reconciliation explanation.

Some changes may still apply directly depending on tenant control setup, but billing users should assume financially sensitive actions may enter approval.

### Approval Decision Guide

| Decision | Use when |
|---|---|
| Approve | Data is complete, justified, expected, and financially correct. |
| Reject | Data is wrong, unsupported, duplicate, or unclear. |
| Ask for correction | Business intent is valid but details are incomplete. |
| Escalate | Financial impact or policy interpretation is unclear. |

### What Approvers Should Review By Request Type

#### Customer, Item, Plan, And Charge Setup

Approvers should check:

- Whether the change matches the commercial agreement.
- Whether the customer, hierarchy level, item, and plan context are correct.
- Whether the change can affect future charge calculation or invoice presentation.
- Whether attachments or pricing rationale are sufficient.

#### Upload And File Actions

Approvers should check:

- Whether the file belongs to the correct customer and period.
- Whether reprocessing or deletion could disturb already reviewed billing outputs.
- Whether the action creates a duplication, replacement, or correction risk.

#### Calculated Charges

Approvers should check:

- Whether the amount is explainable from source data and pricing logic.
- Whether pending-input or manual values have supporting evidence.
- Whether approving or rejecting the charge will affect invoice readiness.

#### Invoice And Waiver Actions

Approvers should check:

- Whether the right customer and billing period are being invoiced.
- Whether all required invoice fields are complete.
- Whether grouping, waiver amount, and waiver reason are appropriate.
- Whether the invoice is ready to become the final finance-facing record.

#### Credit Notes And Corrections

Approvers should check:

- Whether the correction method is appropriate.
- Whether the customer, amount, and business reason are traceable.
- Whether the change should be handled as recalculation, waiver, or formal credit.

## What Happens After Submission

After a user submits an approval-controlled action, the object does not immediately behave like a final approved record.

What usually changes after submission:

- The object moves into a pending state.
- The next user action shifts from creation/editing to review and follow-up.
- Downstream workflows may remain blocked until approval finishes.

Examples:

- A customer or item in pending approval may not be safely usable for downstream setup.
- A charge configuration in pending approval may not be usable for calculation.
- A calculated charge in pending approval may not be ready for invoice generation.
- A file in pending approval may not have started validation, transformation, or charge processing.
- An invoice in pending invoice approval is created but not final.
- A waiver in pending approval can block invoice finalization.

## How Approval Outcomes Change Workflow

### Approved

An approved request becomes the accepted version of record.  
What it means operationally: the setup, charge, invoice, or correction can continue into the next billing step.

### Rejected

A rejected request does not simply pause. It usually means the submitted version should not be relied on as final.  
What it means operationally: the user should review the rejection reason, correct the request, and resubmit only if still needed.

### Pending

Pending means a business decision is still outstanding.  
What it means operationally: users should avoid assuming the object is active, billable, or finance-ready until the approval decision is completed.

## Maker-Checker In Practice

Maker-checker control is not only about user-role design. It affects day-to-day billing operations.

In practice, maker-checker helps prevent:

- Self-approval of financially sensitive actions.
- Hidden commercial changes without second review.
- Weak audit trails during customer disputes or finance review.

Good maker-checker behavior means:

- The creator prepares enough evidence for another person to validate the request.
- The approver is able to independently understand the billing impact.
- The request can later be reconstructed during audit or reconciliation review.

## Roles And Permissions

Use least privilege: give users only the access needed for their job.

| Role | Typical access |
|---|---|
| System Admin | Manage users, roles, configuration, and admin settings. |
| Billing Operations | Create customers, plans, charges, uploads, and invoices. |
| Finance Approver | Review and approve financial/configuration changes. |
| Finance Viewer | View invoices, charges, reports, and exports. |
| Auditor | Read-only access to history, approvals, and reports. |

Maker-checker control should keep creators and approvers separate for financial changes. A user who creates a charge, invoice, file action, or credit note should not normally approve the same request.

### Role Design Principles

Role design works better when teams separate:

- Setup creators from financial approvers.
- Operational upload users from invoice approvers.
- Read-only reporting users from configuration editors.

This reduces accidental billing changes and keeps approval queues meaningful.

## User Management

User management covers onboarding, role assignment, activation, deactivation, and access review.

| Field | Meaning | Example |
|---|---|---|
| Name | User display name. | Priya Sharma |
| Email | Login/contact identity. | priya.sharma@example.com |
| Role | Access group assigned to user. | Finance Approver |
| Status | Whether user is invited, active, or inactive. | active |
| Group/Tenant | Organization scope for user. | ACME Payments Group |

Access review should happen regularly for users who can approve invoices, approve waivers, reject charges, or manage configuration.

## Invoice Field Configuration

Invoice field configuration controls the dynamic invoice-form fields that users fill while creating an invoice batch from approved charges.

This configuration is useful when finance needs structured invoice metadata beyond the calculated charge lines themselves.

Typical uses:

- PO number required before invoicing a customer.
- Posting date required for accounting entry.
- Due date required for receivables follow-up.
- Reference number, billing note, or custom finance metadata required for export or audit.

Each configured field belongs to a section and has:

| Parameter | Meaning | Example |
|---|---|---|
| Section Name | Groups related invoice fields together. | `Finance Dates` |
| Field Name | User-facing label shown on the invoice form. | `Due Date` |
| Field Type | Allowed input type. | `Date` |
| Required | Whether invoice creation is blocked until a value is provided. | `Yes` |
| Default Value | Optional starting value shown to the user. | `Net 30` note or default text |

Supported field types are:

- `Text`
- `Number`
- `Date`

How it affects users later:

- These fields appear in the `Create Invoice` modal when approved charges are converted into an invoice batch.
- Required fields must be completed before invoice creation can succeed.
- The invoice batch stores field data against this configuration, so field names and sections should stay business-friendly and stable.

Good practices:

- Keep section names simple, for example `Finance Dates`, `Reference Details`, or `Notes`.
- Mark fields as required only when invoice creation should genuinely stop without them.
- Use clear labels such as `PO Number`, `Posting Date`, or `Customer Invoice Reference`.
- Avoid creating duplicate fields with different labels for the same business concept.

Example:

```text
Section: Finance Dates
Field: Posting Date
Type: Date
Required: Yes

Section: Finance Dates
Field: Due Date
Type: Date
Required: Yes

Section: Reference Details
Field: PO Number
Type: Text
Required: No
```

## Invoice Grouping Rules

Invoice rule configuration controls how approved charges are grouped for billing detail and invoice preparation.

This is not a pricing rule and not a transaction filter. It is a billing packaging rule that says:

- which configured charges should travel together as one grouped billing set
- which approved charges should appear under the same invoice rule bucket
- which charges remain ungrouped and therefore need separate handling

An invoice rule is created by selecting one customer or hierarchy branch and mapping one or more charge configurations to the same rule.

### What An Invoice Rule Actually Controls

An invoice rule mainly controls downstream grouping behavior:

- grouped billing detail
- invoice preparation from approved charges
- operational review of which charges belong together

It does not change:

- charge calculation formula
- charge amount
- charge cadence
- item master setup
- invoice field configuration

### What Can Be Grouped Together

In practice, a rule can include different charge types as long as they belong to the same billing customer context and should move together operationally.

Example grouped rule:

```text
Rule Name: ACME Monthly Billing Rule
Customer: ACME Payments Group
Included Charges:
- ACME Composite Monthly fees
- ACME Progressive Transaction Fee
- ACME Volume Tiered Fee 1
```

This means those approved charges are treated as one grouped billing package for that customer branch instead of appearing only as unrelated individual charges.

### Key Constraints

Users should understand these constraints before creating or editing rules:

| Constraint | What it means |
|---|---|
| One charge can belong to only one invoice rule at a time. | If a charge is already grouped under another rule, it cannot be reused in a second active rule until it is removed from the first one. |
| Rule names should be unique within the same group/customer context. | Reusing the same rule name creates confusion during grouped billing review and can be rejected by validation. |
| Group charges that should invoice together for the same billing relationship. | Do not mix unrelated commercial buckets just because they share a customer name. |
| Charges not mapped to a rule remain ungrouped. | Ungrouped charges may still exist in billing workflow, but they do not benefit from invoice-rule grouping. |
| Editing or removing a rule becomes riskier after billing has started using it. | If grouped charges have already progressed into billing or invoice workflow, ungrouping can be blocked or operationally disruptive. |

### How To Decide Whether Charges Should Share A Rule

Put charges in the same invoice rule when all of these are true:

- the same billing customer should see them together
- finance expects them to travel as one grouped billing package
- the lines belong to the same commercial bill or invoice grouping intent

Split into separate rules when any of these differ:

- separate invoice presentation is needed
- different billing ownership or commercial package exists
- one set should stay grouped while another should stay independently reviewable

Example:

```text
Use one rule:
- Monthly platform fee
- Transaction processing fee
- Composite service fee

Use separate rules:
- Core processing charges
- One-off adhoc support recovery
```

### What Happens If No Rule Is Configured

If a charge has no invoice rule mapping:

- it remains ungrouped in grouped-billing views
- it may require manual selection or separate handling during invoice preparation
- users may ask why the charge exists in approved charges but does not appear under the expected grouped bucket

This is one of the most common causes of “the charge exists but it is not grouped correctly” questions.

### Ungrouping Or Removing A Rule

Ungrouping removes the charge-to-rule relationship.

Use it when:

- the wrong charges were grouped together
- a charge should move to another rule
- the rule is no longer needed

Be careful when:

- approved charges under that rule have already moved into billing workflow
- users are relying on that grouped structure for invoice preparation
- finance or operations already recognizes the rule name operationally

If a rule has already been used in downstream billing processing, the platform can prevent deletion or require the user to resolve dependent billing activity first.

## Reports And Analytics

Reports help users review billing, charge, invoice, upload, customer, and revenue data.

| Filter | Meaning | Example |
|---|---|---|
| Customer | Limits results to one customer or hierarchy branch. | ACME Payments India Pvt Ltd |
| Billing Period | Month/year or date range. | March 2026 |
| Status | Workflow state filter. | approved, pending_approval, invoiced |
| Charge Name | Finds records for a specific fee. | Successful Transaction Fee |
| Invoice Number | Finds a specific invoice. | INV-2026-00015 |
| File Name | Finds upload/processing records. | march_transactions.csv |

Example:

```text
Report: Monthly Revenue
Customer: ACME Payments India Pvt Ltd
Period: March 2026
Status: invoiced

Platform Fee = INR 50,000
Successful Transaction Fee = INR 36,000
Waiver = INR 5,000
Net Invoice Total = INR 81,000
```

### The Main Reporting Views Serve Different Jobs

Users should not treat all report screens as interchangeable.

The main views typically answer different questions:

- Customer view: which customers currently have charges in a given workflow state.
- Charge view: which individual calculated charges exist and what their details are.
- Approved charges or billing details: which approved charges are moving toward invoicing.
- Invoice list: which invoice batches exist and what their current invoice state is.
- Invoice detail: which lines and waivers make up a selected invoice.

The best report depends on the question. Many reconciliation mistakes happen because users open the right data in the wrong view.

### Customer View

Customer view is best for a high-level operational summary.

It is useful when users want to understand:

- Which customers currently have pending or draft charges.
- How many charges sit under a customer for a given period.
- Which hierarchy branch needs review first.

Users should interpret customer view as a summary lens, not as a final amount view. It is good for queue management and prioritization, but not enough by itself for amount-level investigation.

### Charge View

Charge view is best for row-level billing investigation.

It is useful when users want to understand:

- Which charge name produced the amount.
- Which customer and hierarchy the charge belongs to.
- Which charge type and workflow status it has.
- Whether the amount shown is still draft, pending approval, approved, rejected, or already invoiced.

Charge view is usually the right place to investigate a specific billing line before asking why it did or did not reach invoice stage.

### Grouped Billing Detail

Grouped billing detail is best when users want to understand invoicing structure rather than only raw charge creation.

It is useful when users want to know:

- Which approved charges are grouped together under the same invoice rule.
- Whether the grouping logic is behaving as expected.
- Which commercial grouping produced a billing package.

Users should interpret grouped detail as:

- "how the platform is preparing charges to travel together"

not:

- "final invoice truth in every case"

This distinction matters because grouped detail reflects grouping logic and approved charge packaging, while final invoice state can still depend on invoice approval, waiver handling, and invoice-level fields.

### Ungrouped Billing Detail

Ungrouped billing detail is best for finding approved charges that have not been absorbed into the grouped billing path.

It is useful when users want to know:

- Which charges remain outside invoice-rule grouping.
- Whether orphaned or manually handled charges exist.
- Whether search and pagination should be used to isolate a subset of charges.

Ungrouped detail is especially helpful during reconciliation when users know the charge exists somewhere, but it is not appearing where the grouped invoice workflow would normally place it.

### Invoice List

Invoice list is best for invoice-level operational tracking.

It is useful when users want to understand:

- Which invoice batches exist for a customer or period.
- Whether an invoice is pending approval, pending waiver approval, rejected, or invoiced.
- What billing period, due date, posting date, and invoice number are attached to the batch.

Users should interpret invoice list as the batch-level lifecycle view, not as a substitute for detailed line-level analysis.

### Invoice Detail

Invoice detail is best when users need the final breakdown behind an invoice batch.

It is useful when users want to understand:

- Which charge lines are inside the invoice.
- Which waiver lines are present.
- Which customer snapshot and billing context were used.
- Why the invoice total is what it is.

Invoice detail is the right place to compare:

- expected line items
- applied waivers
- customer context
- final amount

when finance or support asks for explanation of a specific invoice.

## How To Choose The Right Report For The Question

Use this mental guide:

- "Which customers need attention?" -> customer view
- "Which charge line is wrong?" -> charge view
- "Why did grouped packaging look different?" -> grouped billing detail
- "What is not grouped yet?" -> ungrouped billing detail
- "What happened to this invoice?" -> invoice list
- "Why is this invoice total this amount?" -> invoice detail

Choosing the right report first is often more valuable than adding more filters to the wrong report.

## What Report Filters Usually Mean In Practice

Filters are not just search helpers. They define the business slice being compared.

### Customer Filter

Use this to isolate one billed entity or hierarchy branch.  
Common mistake: comparing a child-level operational customer with a parent-level billed invoice.

### Billing Period Filter

Use this to keep the comparison inside one reporting window.  
Common mistake: mixing March activity, April correction, and May invoice approval in the same mental total.

### Status Filter

Use this to decide whether the question is about work-in-progress or finalized output.  
Common mistake: comparing `draft`, `pending_approval`, `approved`, and `invoiced` records as though they mean the same thing financially.

### Charge Name Or Search Filter

Use this to isolate a fee or rule family.  
Common mistake: expecting search to explain missing records when the real issue is grouping, status, or customer mismatch.

### Invoice Number Filter

Use this when finance or support already knows the exact invoice being questioned.  
Common mistake: trying to debug invoice totals from a broad customer list without narrowing to the invoice batch.

## How To Read Totals Without Misleading Yourself

Totals only make sense when the comparison set is aligned.

Users should confirm all of these before trusting a total:

- Same customer or billed hierarchy
- Same billing period
- Same workflow stage
- Same currency context
- Same grouping logic
- Same treatment of waivers and corrections

If even one of these differs, two correct totals can still look inconsistent.

## Why Report Totals And Invoice Totals Commonly Differ

A report total may differ from an invoice total for legitimate reasons such as:

- Some charges are still pending or rejected.
- Some charges are approved but not yet invoiced.
- Waivers reduce invoice amount after charge approval.
- Credit notes or retrospective corrections belong to a different timing lens.
- FX changes invoice amount relative to charge-level review.
- Grouping rules move only some charges into a given invoice path.

This means "report mismatch" is often a workflow-interpretation problem before it is a calculation problem.

## Reporting Patterns That Help Reconciliation

Good reconciliation usually follows a sequence instead of jumping directly to a final mismatch conclusion.

Suggested sequence:

1. Start with customer or invoice list to locate the right business slice.
2. Move to charge view or billing detail to inspect contributing lines.
3. Check workflow status for each stage.
4. Confirm waivers, corrections, and FX treatment.
5. Only then compare the expected and actual totals.

This is usually faster than starting from a CSV export and trying to infer workflow state afterward.

## Exports And When To Use Them

Exports are useful when finance, audit, or support needs a portable snapshot for offline review.

Exports are most useful when:

- Users need to share a point-in-time report outside the platform.
- Reconciliation requires spreadsheet comparison.
- Support investigation needs row-level evidence.

Users should remember:

- Export is still shaped by the same filters as the report view.
- Exporting the wrong slice just creates a bigger wrong answer.
- Exporting all rows is not better if the business question is narrow.

## Using Reports For Approval Follow-Up

Reports are often the fastest way to answer approval-related questions such as:

- Which charges are still pending approval?
- Which invoices were rejected this month?
- Which customer changes are not yet reflected in billing output?
- Whether a corrected amount eventually became invoiced.

Useful review filters usually include:

- Status
- Billing period
- Customer
- Invoice number
- Charge name
- File name

When approval and billing totals do not seem to match, compare the report filters with the actual workflow state first. Many mismatches come from comparing pending, rejected, and finalized objects in the same mental bucket.

## Approval Problems Users Commonly Misread

Approval issues are often misunderstood as calculation issues when the real problem is workflow state.

Common examples:

- A charge amount is correct, but invoice generation is blocked because the charge is still pending approval.
- An invoice exists, but finance sync is blocked because the invoice is not finalized.
- A correction request looks missing, but it is actually rejected or still pending.
- A file was uploaded successfully, but downstream work is paused because approval did not complete.

## Common Reporting Misreads

The most common reporting mistakes are interpretation mistakes, not platform errors.

Examples:

- A user compares approved charges with invoiced totals and calls it a mismatch.
- A user expects ungrouped charges to appear in grouped billing detail.
- A user treats customer summary counts as invoice-ready amounts.
- A user compares a corrected invoice with the pre-correction reporting period.
- A user exports a filtered dataset and later forgets which filters were applied.

## Common Mistakes

| Mistake | Impact | Fix |
|---|---|---|
| Same user creates and approves | Maker-checker control is weakened. | Split creator and approver roles. |
| Giving broad admin access | Security and audit risk. | Use role-specific access. |
| Treating pending as if the change is already active | Downstream actions use an unapproved assumption. | Wait for approval outcome before relying on the change. |
| Approving without understanding downstream billing impact | Wrong customer, charge, or invoice behavior may go live. | Review calculation, customer, period, and evidence first. |
| Rejecting without clear reason | Users cannot fix the request efficiently. | Record a usable rejection reason. |
| Using customer view to explain final invoice amount | Summary counts are mistaken for finalized billing truth. | Move from summary view to charge, billing detail, or invoice detail as needed. |
| Comparing grouped and ungrouped views as if they were duplicates | Users assume a reporting conflict where the views are serving different purposes. | Decide whether the question is packaging, orphaning, or final invoicing. |
| Trusting totals across mixed statuses | Draft, approved, pending, and invoiced rows are blended into one misleading total. | Align the status filter before comparing amounts. |
| Missing required invoice field | Invoice creation or approval is blocked. | Configure and complete required fields. |
| Overlapping grouping rules | Charges may group unexpectedly or remain outside the intended invoice run. | Keep rule coverage clear or split rules. |
| Assuming every operational problem is a calculation bug | The real blocker may be approval state. | Check workflow state before recalculation or reprocessing. |
| Report totals differ from invoice | Filters, waivers, FX, or rejected charges may differ. | Compare invoice detail lines and filters. |
