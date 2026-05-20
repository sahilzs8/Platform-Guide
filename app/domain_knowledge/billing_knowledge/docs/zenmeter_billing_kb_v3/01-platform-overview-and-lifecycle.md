---
title: Platform Overview and Billing Lifecycle
doc_type: overview
domain: platform
related_domains: [customer, plan, charge, transaction_upload, invoice, credit_note, approval, oracle_sync]
keywords: [billing platform, billing lifecycle, ZenMeter, setup, invoice, charge, approval, reconciliation]
---

# Platform Overview and Billing Lifecycle

ZenMeter is a billing platform for configuring customer billing setup, calculating charges, approving financial records, generating invoices, and supporting downstream finance reconciliation.

The platform should be understood as a lifecycle, not as isolated screens.

## End-To-End Billing Flow

```text
Customer and hierarchy setup
Item master setup
Plan or contract setup
Charge configuration
Configuration approval where enabled
Transaction or usage input
File upload approval where enabled
Charge calculation
Calculated charge review and approval
Invoice field configuration
Invoice generation
Invoice approval
Credit note or adjustment when needed
Oracle or finance sync where enabled
Reports and reconciliation
```

## Main Business Objects

| Object | What it means | Why it matters |
|---|---|---|
| Customer | Billing party or hierarchy entity. | Determines who is billed and how activity rolls up. |
| Hierarchy | Parent-child structure between customers/entities. | Controls rollups, billing level, reporting, and grouping. |
| Item Master | Product or service catalog item. | Classifies charges and invoice lines. |
| Plan / Contract | Commercial agreement for a customer. | Authorizes charges and defines validity context. |
| Charge | Billing rule that calculates a billable amount. | Converts commercial terms or usage into money. |
| Transaction Upload | File or source input for usage-based billing. | Supplies data used by charge calculation. |
| Calculated Charge | Output amount produced by charge logic. | Must usually be reviewed before invoicing. |
| Invoice | Customer-facing billing document or batch. | Groups approved charges for billing and finance. |
| Credit Note | Customer credit or adjustment. | Corrects, reduces, or credits billing amounts. |
| Approval | Configurable maker-checker review gate. | Preserves audit control before setup, processing, calculated amount, invoice, or correction becomes effective. |
| Invoice Field Configuration | Dynamic invoice form setup. | Controls required invoice fields such as invoice number, posting date, due date, PO number, notes, or tenant-specific metadata. |

## Approval Gates

Approval is configurable and can have one or more levels depending on tenant setup and action type. Users should not assume that one approval completes every lifecycle stage.

| Approval gate | Applies to | Why it matters |
|---|---|---|
| Configuration approval | Customer, item master, plan, and charge create/edit/delete. | Makes setup usable for later billing steps. |
| File approval | Transaction or report upload, delete, or reprocess actions. | Allows uploaded data to proceed into validation, transformation, and charge processing. |
| Calculated charge approval | Amounts produced by calculation or manual charge entry. | Makes the calculated amount eligible for invoice generation. |
| Invoice approval | Invoice batch created from approved charges. | Finalizes the invoice as `invoiced`. |
| Adjustment approval | Waiver, credit note, or correction. | Controls billing reductions and corrections. |

## Lifecycle Dependencies

| Stage | Depends on | Output |
|---|---|---|
| Customer setup | Hierarchy model and customer details. | Active customer/entity. |
| Item master setup | Product/service catalog details, item classification, and finance/tax mapping where required. | Active item master usable in charges and invoice lines. |
| Plan setup | Active customer and contract dates. | Active plan/contract. |
| Charge setup | Customer, item master, plan, pricing type, cadence, optional file schema, and configuration approval where enabled. | Active charge configuration usable for calculation. |
| Upload processing | File type, schema, period, valid file content, and file approval where enabled. | Processed records available for calculation. |
| Charge calculation | Active charge, matching source data, conditions, and cadence. | Calculated charge amount. |
| Calculated charge approval | Calculated amount, supporting evidence, and approver review. | Approved charge eligible for invoice. |
| Invoice field configuration | Finance-required invoice metadata, field types, required flags, field order, and tenant-specific invoice fields. | Dynamic invoice fields available during invoice creation. |
| Invoice generation | Approved calculated charges, billing customer, grouping rule, and configured required invoice fields. | Invoice batch awaiting invoice approval where enabled. |
| Invoice approval | Invoice batch, charge lines, invoice fields, amount, and approval reason where required. | Final invoice with `invoiced` status. |
| Finance sync | Finalized invoice and valid finance/customer/accounting details. | ERP or finance reference. |

## Common User Questions

| User question | Where to look |
|---|---|
| What should be configured first? | Customer, item master, plan, then charge. |
| Why is a charge not invoiced? | Check calculation, approval, grouping, invoice period, and invoice status. |
| How does a customer hierarchy affect billing? | Check hierarchy level, parent customer, and billing-enabled level. |
| Why did reconciliation show a mismatch? | Check charge status, invoice grouping, waivers, credit notes, FX, and sync status. |
