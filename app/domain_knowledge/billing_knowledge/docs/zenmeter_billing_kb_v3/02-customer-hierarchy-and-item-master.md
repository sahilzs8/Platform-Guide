---
title: Customer, Hierarchy, and Item Master
doc_type: entity_reference
domain: customer
related_domains: [hierarchy, item_master, plan, charge, invoice, reporting]
keywords: [customer, hierarchy, parent customer, billing customer, merchant, item master, item code, tax, billing currency]
---

# Customer, Hierarchy, and Item Master

Customer, hierarchy, and item master setup are foundational. Plans, charges, uploads, invoices, and reports depend on these records being active and correctly configured.

## Customer

A customer is the business or individual entity used across billing setup, charge calculation, invoice generation, reporting, and reconciliation.

### Customer Name

Required: Yes  
Meaning: Legal or business display name used across billing screens and reports.  
Billing impact: Appears in plan selection, charge review, invoice lists, reports, and customer-facing billing context.  
Example: `ACME Payments India Pvt Ltd`

### Customer Type

Required: Yes  
Meaning: Classifies whether the customer is a business or individual.  
Billing impact: Helps determine applicable customer metadata and tax handling.  
Example: `Business`

### Industry

Required: Yes  
Meaning: Business category of the customer.  
Billing impact: Used for segmentation, profile context, and reporting.  
Example: `Payments`

### Customer Code

Required: Optional  
Meaning: Internal customer identifier or account code.  
Billing impact: Useful for finance/accounting reconciliation and external mapping.  
Example: `ACME-PAY-001`

### External Reference ID

Required: Optional  
Meaning: Identifier from CRM, ERP, or another source system.  
Billing impact: Helps reconcile platform records with external systems.  
Example: `CRM-87291`

### Valid From

Required: Yes  
Meaning: Date from which the customer becomes usable for billing setup.  
Billing impact: Plans and charges should not start before the customer is valid.  
Example: `2026-04-01`

### Valid To

Required: Optional  
Meaning: Date after which the customer should not be used for new billing activity.  
Billing impact: Helps prevent future billing setup against inactive relationships.  
Example: `2027-03-31`

## Customer Hierarchy

Hierarchy defines parent-child relationships between customer entities. It controls rollups, billing grouping, inherited context, reporting, and which entity receives invoices.

Many downstream billing issues that appear to be charge, invoice, or report problems are actually hierarchy setup problems. If the hierarchy is wrong, the platform can calculate activity for one entity but roll billing up to another, or block billing setup at the wrong level.

### What Hierarchy Changes In Practice

Hierarchy affects:

- Where transaction or operational activity is recorded.
- Which customer/entity a plan or charge is attached to.
- Which ancestor or child is treated as the billing customer.
- How invoice grouping and reporting roll up amounts.
- Which custom attributes, billing settings, or FX settings apply at each level.
- Whether billing is enabled at one level but intentionally disabled at another.

Typical mental model:

```text
Operational activity may happen at a lower entity such as merchant or account.
Commercial setup may exist at that same level or at a parent level.
Billing may roll up to a parent billing customer.
Reports may need both the activity-level view and the billed-entity view.
```

### Hierarchy Level

Required: Yes  
Meaning: Position of the customer in the configured hierarchy.  
Billing impact: Determines whether the record acts as a group, billing entity, merchant, or child entity depending on setup.  
Example: `Merchant`

What changes because of it:

- Whether the record can be created as a root or must be created under a parent.
- Which hierarchy-specific attributes are required.
- How level order is assigned.
- Whether charges at this level are usually operational, billing-facing, or both.

### Parent Customer

Required: Conditional  
Meaning: Parent node under which a non-root customer is created.  
Billing impact: Controls rollups, grouping, inherited context, and billing relationship.  
Example: `ACME Payments Group`

What changes because of it:

- Child entity level order is based on the parent.
- The child becomes part of that parent’s ancestry and rollup chain.
- Invoice and report totals may roll up through this parent path.
- Deletion, billing, and hierarchy edits are constrained by ancestry.

Important behavior:

- Root-level customers have no parent.
- Non-root customers require a valid parent.
- Child hierarchy level must align with the configured parent-to-child order.

### Billing Enabled Level

Required: Conditional  
Meaning: Hierarchy level where invoicing is expected.  
Billing impact: Charges may calculate at one level and invoice at another depending on billing configuration.  
Example: `Customer`

What changes because of it:

- Which node is treated as the billing customer.
- Whether lower-level activity rolls up to a parent for invoice generation.
- Whether users should expect invoice totals at merchant/entity level or parent level.

Important behavior:

- Billing should not be enabled at conflicting levels in the same ancestry path.
- If billing already exists at another level in the hierarchy, enabling billing at the wrong level can be rejected.
- Reports may still show child activity even when the invoice is raised to a parent.

### Root, Parent, And Child Behavior

Use this model when deciding where to create a customer record.

| Type of node | Typical behavior | Watch out for |
|---|---|---|
| Root | Top of the hierarchy, no parent, level order starts here. | Do not treat every customer as root if billing actually rolls up by hierarchy. |
| Parent / intermediate | Sits between root and lower operational entities. | Wrong parent placement can distort invoice grouping and reports. |
| Leaf / child | Lowest or operational level where activity is recorded. | Billing may still happen at a parent even when activity is captured here. |

### Level Order And Hierarchy Progression

The platform uses level order to maintain hierarchy depth.

In practice this means:

- Root entities start at the top level.
- Child entities usually get `parent level + 1`.
- A child cannot be inserted at an arbitrary level that breaks hierarchy progression.
- Hierarchy depth is controlled by the configured hierarchy model.

For user-facing understanding, treat level order as the platform's way of keeping a configured hierarchy path structurally valid.

Example hierarchy levels:

```text
Level 1: Group
Level 2: Customer
Level 3: Merchant
Level 4: Account
```

In this example, a `Merchant` should sit under a `Customer`, and an `Account` should sit under a `Merchant`. A child should not be inserted at a level that skips or breaks the configured order.

### Hierarchy Configuration

Admins configure available hierarchy levels before business users create customers.

Each hierarchy level can define:

- Name of the level
- Optional description
- Metadata attributes
- Which attributes are required
- Relative position in the hierarchy

Example:

```text
Hierarchy Level: Merchant
Level Order: 3
Parent Level: Customer
Description: Entity where transaction activity is recorded
Required Attribute: merchant_code
Optional Attribute: region
```

This matters because two customers at different hierarchy levels may require different attributes even if they look similar in business conversation.

### Hierarchy Example

```text
Level 1 - Group: ACME Payments Group
  Level 2 - Customer: ACME Payments India Pvt Ltd
    Level 3 - Merchant: ACME Bengaluru Merchant
      Level 4 - Account: ACME Bengaluru Settlement Account

Activity may be captured at merchant level.
Account-level records may be used for operational segmentation or settlement context.
Billing may roll up to ACME Payments India Pvt Ltd.
Reports may show account-level, merchant-level, and parent-level views depending on the selected report.
```

Another useful interpretation:

```text
ACME Payments Group                 -> Group level, top-level parent
ACME Payments India Pvt Ltd         -> Customer level, billing customer
ACME Bengaluru Merchant             -> Merchant level, operational entity where transactions originate
ACME Bengaluru Settlement Account   -> Account level, lower-level operational or settlement context
```

If a charge is attached at merchant level but billing is enabled at the customer level, invoice generation should be expected at `ACME Payments India Pvt Ltd`, not at `ACME Bengaluru Merchant`.

### Common Hierarchy Patterns

| Pattern | What it usually means | Billing implication |
|---|---|---|
| Group -> Customer | One legal or billing customer under a group. | Invoice often raised at customer level. |
| Group -> Customer -> Merchant | Merchant activity rolls up to customer. | Charges may calculate per merchant but invoice at customer. |
| Group -> Customer -> Merchant -> Account | Account-level activity or settlement context exists under a merchant. | Reports may split by account while billing remains consolidated at customer or merchant level depending on setup. |

### Hierarchy Troubleshooting Questions

Use hierarchy review when users ask:

- Why is this charge showing under the wrong customer?
- Why is invoice generated for the parent and not the child?
- Why does report total not match the entity I selected?
- Why can I not enable billing here?
- Why is parent customer required?
- Why is this customer not visible in downstream setup?

## Customer Billing Details

### Billing Address

Required: Conditional  
Meaning: Address used for invoice and billing communication.  
Billing impact: Should match the legal or billing entity receiving invoices.  
Example: `Tower B, Mumbai, Maharashtra`

### Shipping Address

Required: Conditional  
Meaning: Operational/customer address.  
Billing impact: Useful for customer profile and document context.  
Example: `12 MG Road, Bengaluru, Karnataka`

### Contact Information

Required: Optional  
Meaning: Billing or business contact details.  
Billing impact: Used for support, billing follow-up, and communication.  
Example: `Priya Sharma, finance@example.com`

### Tax Type And Tax ID

Required: Conditional  
Meaning: Tax registration type and tax identifier.  
Billing impact: Supports invoice compliance and should match the billing/legal entity.  
Example: `GSTIN: 29ACMEP1234F1Z5`

### Billing Currency

Required: Optional  
Meaning: Default currency for customer billing context.  
Billing impact: Used for invoice display and FX handling where applicable.  
Example: `INR`

Important hierarchy-sensitive behavior:

- Billing currency is most useful at the entity that actually receives the invoice.
- A child entity may carry operational attributes while the effective billing currency comes from the billing-enabled level.

### Payment Terms

Required: Optional  
Meaning: Due-date expectation for invoices.  
Billing impact: Helps finance determine due dates and receivables timing.  
Example: `Net 30`

### FX Override Config

Required: Conditional  
Meaning: Customer-specific FX configuration that overrides default FX behavior.  
Billing impact: Can change how amounts are converted for that customer.  
Example: `Use custom USD to INR period rates`

Important behavior:

- FX override is typically allowed only at top-level customers.
- If users expect customer-specific FX at a lower child level, confirm whether the billing setup supports that or whether the override must be configured higher in the hierarchy.

### Max Charge Config

Required: Optional  
Meaning: Maximum billing cap for a customer or level.  
Billing impact: Prevents charges from exceeding configured limits where supported.  
Example: `INR 10,00,000 monthly cap`

Important hierarchy-sensitive behavior:

- Users should confirm whether the cap applies at the current entity level or at the billed parent level.

## Item Master

An item master is the product or service catalog record used to classify charges, invoice lines, waivers, and credits. It gives finance and customers a consistent description of what is being billed.

### Item Name

Required: Yes  
Meaning: User-facing name of the product, service, fee, waiver, or adjustment item.  
Billing impact: Appears in charge setup, invoice detail, reports, and approvals.  
Example: `Transaction Processing Fee`

### Item Code

Required: Conditional or optional depending on setup  
Meaning: Short identifier for the item.  
Billing impact: Helps with reporting, finance mapping, and reconciliation.  
Example: `TXN-FEE`

### Item Type

Required: Yes  
Meaning: Classifies the item as a service, product, fee, waiver, or adjustment category.  
Billing impact: Helps classify invoice lines and downstream accounting treatment.  
Example: `Service`

### Unit Of Measure

Required: Optional  
Meaning: Unit used to describe quantity or usage.  
Billing impact: Helps users interpret line items and usage-based billing.  
Example: `transaction`

### Tax Category

Required: Conditional  
Meaning: Tax classification for the item.  
Billing impact: Supports invoice compliance and finance mapping.  
Example: `GST 18%`

### Accounting Code

Required: Conditional  
Meaning: Finance or ERP classification code.  
Billing impact: Useful for downstream posting and reconciliation.  
Example: `REV-TXN-001`

## Setup Workflow

1. Confirm hierarchy model and billing level.
2. Create the root or parent customer if needed.
3. Create child customer/entity under the correct parent.
4. Confirm whether billing should be enabled at this level or at an ancestor level.
5. Add billing, tax, contact, currency, payment, and hierarchy-specific attributes.
6. Create item masters for the products, services, fees, waivers, and credits that may appear in charges or invoices.
7. Submit records for approval if required.
8. Use active customer and item master records in plan and charge setup.

## How Hierarchy Affects Downstream Work

| Downstream area | What hierarchy changes |
|---|---|
| Plan creation | Plan should be attached to the correct customer/entity level. |
| Charge creation | Charge may calculate at child level but still bill to a parent. |
| Transaction upload | Source data may belong to a merchant or account, not the final billing customer. |
| Invoice generation | Billing-enabled entity often determines invoice ownership. |
| Reporting | Operational totals and invoiced totals may appear at different levels. |
| FX | Effective FX behavior may follow the billed entity or top-level override setup. |
| Reconciliation | Mismatches often occur when users compare child activity against parent-level invoices. |

## Common Mistakes

| Mistake | Impact | Fix |
|---|---|---|
| Wrong parent customer | Charges or invoices may roll up incorrectly. | Confirm hierarchy before creating plans or charges. |
| Billing enabled at the wrong level | Invoice generated for unexpected entity or billing setup is blocked. | Confirm where billing should happen in the ancestry path. |
| Treating operational child as billing customer | User expects invoice at child level but platform bills parent. | Check billing-enabled level and invoice grouping expectation. |
| Customer validity starts after plan/charge date | Downstream setup may be blocked or inconsistent. | Align customer, plan, and charge validity. |
| Missing billing currency | Invoice or FX handling may be unclear. | Set billing currency where known. |
| Expecting FX override at a lower child level | FX behavior may not follow that child. | Check whether override must be configured at the top-level billing entity. |
| Tax ID belongs to wrong entity | Invoice compliance risk. | Use tax details for the billing/legal entity. |
| Wrong item master on charge | Invoice line item becomes misleading. | Select the item that best represents the fee. |
