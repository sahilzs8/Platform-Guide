---
title: UI Navigation Flows
doc_type: ui_workflow
domain: ui_navigation
related_domains: [customer, hierarchy, tax, billing_configuration, item_master, plan, charge, pricing, cadence, conditions, approval, transaction_upload, billing_calculation, invoice, credit_note]
keywords: [ui navigation, create customer, add customer, customer form, customer wizard, parent customer, hierarchy level, tax type, billing configuration, max amount, create item master, add item, item name, SKU, HSN tax code, unit, pcs, create plan, add plan, assign customer, escalations, create charge, fixed unit based, unit amount, pricing type, billing cadence, charge conditions, transaction upload, file approval, billing calculations, approved charges, create invoice, invoice approval, create credit note, credit note approval]
---

# UI Navigation Flows

This file describes user-facing screen flows. It should be used when a user asks how to navigate the billing UI, where to enter a field, which section contains a setting, or what values to use while creating a record.

## Create Customer - Overview

Use this flow to create a customer or hierarchy entity from the Billing module.

Navigation path:

```text
Billing > Customers > Add Customer
```

The Add Customer page is organized as a multi-section form. The left-side stepper shows completion status for each section. Completed sections show a green completion indicator. The main sections are:

- Basic Information
- Contact Information
- Hierarchy Structure
- Tax Information
- Custom Attributes
- Billing Configuration

The top-right action is `Save Customer`. Use it only after the required sections are complete.

Example demo record:

```text
Customer Name: ACME Payments Group
Customer Code: ACME-GRP-001
Hierarchy Level: Group
Billing Currency: INR
Invoice Frequency: Quarterly
Payment Terms: 45 Net
```

For child hierarchy records, use the same screen but change the hierarchy level and select a parent customer. For example, a merchant should be created under a customer, and an account should be created under a merchant.

## Create Customer - Basic Information

Use the Basic Information section to enter the customer display identity, customer classification, validity period, and address.

Fields visible in this section:

| Field | Required | What to enter | Example |
|---|---|---|---|
| Customer Name | Yes | Legal or business display name used across billing setup, lists, plans, and invoices. | `ACME Payments Group` |
| Customer Code | Optional | Short identifier for reconciliation or external mapping. | `ACME-GRP-001` |
| Customer Type | Yes | Type/classification of the customer. Select from the dropdown. | `Business` |
| Industry | Yes | Business category of the customer. Select from the dropdown. | `Services` |
| Valid From | Yes | Date from which the customer can be used in billing setup. | `01/04/2026` |
| Valid To | Optional | End date after which the customer should not be used for new billing setup. Leave blank for an ongoing customer. | blank |
| Shipping Address Line 1 | Recommended | Primary address line. | `10 Embassy Tech Village` |
| Shipping Address Line 2 | Optional | Additional address detail. | blank |
| City | Recommended | City for the address. | `Bengaluru` |
| State | Recommended | State for the address. | `Karnataka` |
| Copy to Billing Address | Optional | Toggle on when billing address is the same as shipping address. | enabled |

Recommended demo values:

```text
Customer Name: ACME Payments Group
Customer Code: ACME-GRP-001
Customer Type: Business
Industry: Services
Valid From: 01/04/2026
Valid To: blank
Shipping Address Line 1: 10 Embassy Tech Village
City: Bengaluru
State: Karnataka
Copy to Billing Address: enabled
```

Important behavior:

- If `Copy to Billing Address` is enabled, the billing address fields are populated from the shipping address and become read-only or auto-filled.
- Use a stable customer code in demos because later plan, charge, upload, and invoice flows may refer to this customer.

## Create Customer - Contact Information

Use the Contact Information section to add the contact person for billing or operational communication.

Fields visible in this section:

| Field | Required | What to enter | Example |
|---|---|---|---|
| First name | Optional | Contact person's first name. | `Ananya` |
| Last name | Optional | Contact person's last name. | `Rao` |
| Salutation | Optional | Prefix selected from dropdown. | `Mrs.` |
| Email | Optional | Contact email for billing communication. | `billing.ops@acmepayments.com` |
| Phone Number code | Optional | Country calling code. | `+91` |
| Phone Number | Optional | Contact number. | `9872437839` |
| Add Contact | Conditional | Adds the entered contact into the contact table. | Click after filling contact fields |

Recommended demo values:

```text
Salutation: Mrs.
First name: Ananya
Last name: Rao
Email: billing.ops@acmepayments.com
Phone code: +91
Phone Number: 9872437839
```

Important behavior:

- The contact fields are optional on the screen, but adding a billing contact makes the customer record easier to identify and support.
- After entering contact details, use `Add Contact` if the UI requires contacts to be added to the table before saving.

## Create Customer - Hierarchy Structure

Use the Hierarchy Structure section to place the customer record into the configured customer hierarchy.

Fields visible in this section:

| Field | Required | What it controls | Example |
|---|---|---|---|
| Hierarchy Level | Yes | The level of the record in the configured hierarchy. | `Group` |
| Parent Customer | Conditional | Parent under which this customer/entity is created. Required for non-root levels. | `ACME Payments India Pvt Ltd` |

The hierarchy level dropdown can include:

- Account
- Customer
- Group
- Merchant

For the root demo record:

```text
Hierarchy Level: Group
Parent Customer: blank / disabled
```

For the full ACME hierarchy, create records in this order:

| Order | Hierarchy Level | Customer Name | Parent Customer |
|---|---|---|---|
| 1 | Group | `ACME Payments Group` | blank |
| 2 | Customer | `ACME Payments India Pvt Ltd` | `ACME Payments Group` |
| 3 | Merchant | `ACME Bengaluru Merchant` | `ACME Payments India Pvt Ltd` |
| 4 | Account | `ACME Bengaluru Settlement Account` | `ACME Bengaluru Merchant` |

Important behavior:

- `Group` is the root level in this demo, so the Parent Customer field is not used.
- For `Customer`, `Merchant`, and `Account`, select the correct parent before saving.
- Wrong parent selection can affect rollups, plan assignment, charge eligibility, invoices, and reporting.

## Create Customer - Tax Information

Use the Tax Information section to capture tax classification and tax identifier details.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Tax Type | Optional | Tax regime or tax handling selected from dropdown. | `GST` |
| Tax ID | Optional | Tax registration or identifier for the selected tax type. | `29ACMEP1234F1Z5` |

Tax Type dropdown values shown in the UI:

- GST
- Sales Tax
- Tax Exempt
- VAT

Recommended demo values:

```text
Tax Type: GST
Tax ID: 29ACMEP1234F1Z5
```

Important behavior:

- Use `GST` for the ACME India demo.
- Use `Tax Exempt` only when the customer should not be taxed.
- Tax details are optional in the screen, but they may be important for invoice correctness and downstream finance handling.

## Create Customer - Custom Attributes

Use the Custom Attributes section to add configured hierarchy or tenant-specific metadata.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Attribute Type | Optional | Configured attribute name selected from dropdown or entered depending on setup. | `group_region` |
| Attribute Value | Optional | Value for the selected attribute. | `India` |
| Add Attributes | Conditional | Adds the entered attribute to the attribute table. | Click after entering attribute type and value |

Recommended demo values by hierarchy level:

| Hierarchy Level | Attribute Type | Attribute Value |
|---|---|---|
| Group | `group_region` | `India` |
| Customer | `billing_region` | `South` |
| Merchant | `merchant_category` | `Payments` |
| Account | `settlement_currency` | `INR` |

Important behavior:

- Attributes may be optional on the screen, but configured required attributes must be completed for the hierarchy level.
- After entering an attribute, use `Add Attributes` if the UI requires attributes to be added to the table before saving.
- Custom attributes are useful for reporting, filtering, downstream mapping, and distinguishing similar hierarchy entities.

## Create Customer - Billing Configuration

Use the Billing Configuration section to set customer billing preferences and optional billing controls.

Fields visible in this section:

| Field | Required | What it controls | Example |
|---|---|---|---|
| Invoice Frequency | Optional | How frequently invoices are expected for this customer. | `Quarterly` |
| Payment Terms | Optional | Due-date/payment term applied for the customer. | `45 Net` |
| Billing Currency | Optional | Currency used for billing this customer. | `INR` |
| FX configuration checkbox | Optional | Enables custom FX behavior where permitted. | leave unchecked |

Recommended demo values:

```text
Invoice Frequency: Quarterly
Payment Terms: 45 Net
Billing Currency: INR
FX configuration: leave unchecked
```

Important behavior:

- The screen notes that FX configuration is inherited from Settings by default.
- FX customization is permitted only at the highest hierarchy level and not for child customers.
- If the customer should follow tenant-level FX settings, leave the FX checkbox unchecked.

## Create Customer - Max Amount Feature

The Features area inside Billing Configuration can add customer-level controls such as `Max Amount`.

Fields visible for the Max Amount feature:

| Field | Required | What it controls | Example |
|---|---|---|---|
| Max Amount | Conditional | Maximum billing cap amount for the customer for the reset period. | `500000` |
| Currency | Conditional | Currency in which the cap applies. | `INR` |
| Reset Frequency | Conditional | How often the cap resets. | `Quarterly Starting from 1 May 2026` |
| Expiry Date | Optional | Date after which the feature stops applying. | blank |

Recommended demo values:

```text
Feature: Max Amount
Max Amount: 500000
Currency: INR
Reset Frequency: Quarterly Starting from 1 May 2026
Expiry Date: blank
```

Meaning:

- `Max Amount` places a customer-level cap for the selected period.
- `Currency` defines the currency of the cap.
- `Reset Frequency` defines when the cap refreshes.
- `Expiry Date` is optional; leave it blank for an ongoing cap.

Use this feature in the demo when you want to show a customer-level billing control. If the demo only needs a simple customer setup, it can be skipped.

## Create Customer - Save And Next Checks

After completing the relevant sections, click `Save Customer` in the top-right corner.

Before saving, check:

- Basic Information has Customer Name, Customer Type, Industry, and Valid From.
- Address details are either entered separately or copied from shipping to billing address.
- Hierarchy Level is selected.
- Parent Customer is selected for child records such as Customer, Merchant, or Account.
- Tax Type and Tax ID are entered if tax details are needed for invoicing.
- Custom Attributes are added if required for the selected hierarchy level.
- Billing Configuration is set if invoice frequency, payment terms, billing currency, FX inheritance, or Max Amount are part of the customer setup.

After saving:

- Return to the customer list or customer detail page to confirm the record exists.
- For a full hierarchy demo, create the next child record only after the parent record is saved.
- If approvals are enabled for customer creation, check the Approvals screen for maker-checker status before using the customer in downstream plan or charge setup.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create a customer? | Create Customer - Overview |
| Where do I enter customer name and code? | Create Customer - Basic Information |
| Where do I select Group, Customer, Merchant, or Account? | Create Customer - Hierarchy Structure |
| Why is parent customer disabled? | Create Customer - Hierarchy Structure |
| Where do I enter GST? | Create Customer - Tax Information |
| Where do I add group region or custom attributes? | Create Customer - Custom Attributes |
| Where do I set invoice frequency, payment terms, or billing currency? | Create Customer - Billing Configuration |
| What is Max Amount in customer creation? | Create Customer - Max Amount Feature |

## Create Item Master - Overview

Use this flow to create a product, service, or billable catalog item that can later be referenced from charge and invoice setup.

Navigation path:

```text
Billing > Item master > Add an Item
```

The Item Masters list page shows existing items and has:

- Search box: `Search Items`
- Filter button: `Apply Filters`
- Top-right action: `Add an Item`
- Table columns: Item Name, SKU, Type, Description, Status, Units, HSN/Tax Code, Selling Price, Purchase Price, Action

If no items exist, the list shows `No data`. After saving an item, it appears in the Item Masters table with status such as `Active`.

Example demo item:

```text
Item Name: UPI Transaction Processing
SKU: ACME-UPI-TXN-001
Item Type: Service
Unit: Pieces (pcs)
Currency: INR
HSN/Tax Code: 998319
```

## Create Item Master - Basic Information

Use the Basic Information section on the Add an Item screen to define the item identity, item classification, unit, pricing defaults, tax code, and description.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Item Name | Yes | Display name of the billable item. Used in item lists, charge setup, and invoice line context. | `UPI Transaction Processing` |
| SKU | Yes | Unique stock keeping unit or item code used to identify the item. | `ACME-UPI-TXN-001` |
| Item Type | Yes | Classification of the item, selected from the dropdown. | `Service` |
| Unit | Optional | Unit of measure for the item. If transaction-specific units are not available, use a count-like unit. | `Pieces (pcs)` |
| Purchase Price | Optional | Cost-side reference price for the item. | `0.00` |
| Selling Price | Optional | Default selling price reference for the item. Charges may still calculate amounts separately. | `0.00` |
| Currency | Recommended | Currency for purchase and selling price fields. | `INR` |
| Stock on Hand | Optional | Inventory quantity if applicable. For service-style billing items, it can be blank. | blank |
| HSN/Tax Code | Recommended | Tax or HSN classification code used for finance/tax reporting. | `998319` |
| Description | Optional | Business explanation of what the item represents. | `Billable item for UPI payment transaction processing fees for ACME merchants. Unit pcs is used as a generic count unit for transaction-based billing.` |

Recommended demo values:

```text
Item Name: UPI Transaction Processing
SKU: ACME-UPI-TXN-001
Item Type: Service
Unit: Pieces (pcs)
Purchase Price: 0.00
Selling Price: 0.00
Currency: INR
Stock on Hand: blank
HSN/Tax Code: 998319
Description: Billable item for UPI payment transaction processing fees for ACME merchants. Unit pcs is used as a generic count unit for transaction-based billing.
```

Important behavior:

- Use `Service` for fee or processing related billing items.
- Use `Pieces (pcs)` when the unit dropdown has physical units such as kg, ml, and pcs, and the item represents transaction count or generic count.
- Keep purchase and selling price as `0.00` when actual billable amounts are expected to come from charge configuration rather than a fixed item price.
- The item can still be used in charge setup even when its selling price is `0.00`, as long as the charge pricing logic defines the amount.

## Create Item Master - Save And List Confirmation

After completing the item form, click `Save Item` in the top-right corner.

Before saving, check:

- Item Name is meaningful and reusable for later charge setup.
- SKU is stable and unique.
- Item Type is selected.
- Unit is selected if the UI expects one for reporting or invoice display.
- Currency is selected when purchase or selling price is present.
- HSN/Tax Code is entered if tax or finance reporting needs it.
- Description explains the item in business terms.

After saving, return to the Item Masters list and confirm:

- The item appears in the table.
- Status is `Active`.
- Unit is shown as `Pieces (pcs)`.
- HSN/Tax Code is shown as `998319`.
- Selling Price and Purchase Price are shown in INR.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create an item master? | Create Item Master - Overview |
| Where do I click to add an item? | Create Item Master - Overview |
| What should I put in Item Name and SKU? | Create Item Master - Basic Information |
| Which unit should I use for a transaction-based service item? | Create Item Master - Basic Information |
| Why is selling price zero for the item? | Create Item Master - Basic Information |
| Where do I enter HSN or tax code? | Create Item Master - Basic Information |
| How do I confirm the item was saved? | Create Item Master - Save And List Confirmation |

## Create Plan - Overview

Use this flow to create a plan or commercial agreement shell for a customer. A plan is created before attaching charges to it.

Navigation path:

```text
Billing > Plan > Add a Plan
```

The Plans list page shows existing plans and has:

- Search box: `Search for plan code, name...`
- Filter button: `Apply Filters`
- Top-right action: `Add a Plan`
- Table columns: Name, Status, Customer, Hierarchy, Time Period, Charges, Escalations, Action

The Add a Plan page is organized as a multi-section form. The left-side stepper shows completion status for each section. The main sections are:

- Basic Information
- Assign Customer
- Escalations

The top-right action is `Save Plan`.

Example demo plan:

```text
Plan Name: ACME India Monthly Billing Plan
Description: Monthly billing plan for ACME Payments India covering transaction processing, settlement, and merchant account charges.
Valid From: 01/04/2026
Valid To: blank
Assigned Customer: ACME Payments Group
Escalations: none initially
```

Important behavior:

- Create the customer hierarchy before creating the plan so the customer appears in the Assign Customer dropdown.
- A plan can exist before charges are attached. The Plan list may show `0 Charges` until charges are added.
- Escalations can be configured only after charges are attached to the plan, based on the screen message shown in the empty escalations state.

## Create Plan - Basic Information

Use the Basic Information section to enter the plan name, description, validity period, and optional attachment.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Plan Name | Yes | Display name of the plan used in plan lists and downstream charge setup. | `ACME India Monthly Billing Plan` |
| Description | Optional | Business description of what the plan covers. | `Monthly billing plan for ACME Payments India covering transaction processing, settlement, and merchant account charges.` |
| Valid From | Yes | Date from which the plan becomes valid for billing setup. | `01/04/2026` |
| Valid To | Optional | End date after which the plan should no longer be used for new billing setup. | blank |
| Attachments | Optional | Supporting document such as contract, agreement, or commercial approval. | skip unless a sample file is available |

Recommended demo values:

```text
Plan Name: ACME India Monthly Billing Plan
Description: Monthly billing plan for ACME Payments India covering transaction processing, settlement, and merchant account charges.
Valid From: 01/04/2026
Valid To: blank
Attachments: skip
```

Important behavior:

- Keep `Valid To` blank for an ongoing plan.
- Use a clear plan name because users will later select or recognize this plan while creating charges.
- Add attachments only when the demo needs to show supporting contract evidence; otherwise the flow can be completed without an attachment.

## Create Plan - Assign Customer

Use the Assign Customer section to choose which customer or hierarchy entity the plan belongs to.

Fields visible in this section:

| Field | Required | What it controls | Example |
|---|---|---|---|
| Select Customer | Yes | Customer or hierarchy node to which the plan is assigned. | `ACME Payments Group` |

The customer selector supports search. Typing part of the customer or hierarchy name, such as `acme`, can help locate `ACME Payments Group` under the `Group` category.

Recommended demo value:

```text
Search: acme
Select Customer: ACME Payments Group
```

Important behavior:

- Select the billing customer or hierarchy level that should own the plan.
- If the expected customer does not appear, confirm that the customer was created and is active.
- If the hierarchy has Group, Customer, Merchant, and Account levels, select the level where the commercial agreement should apply. For a parent-level plan, select the Group or Customer level. For a merchant-specific commercial agreement, select the Merchant level if available and appropriate.

## Create Plan - Escalations

Use the Escalations section to configure charge or feature escalations for a plan when applicable.

Screen behavior shown in the flow:

```text
No escalations yet. Escalations can be added once charges are attached to this plan.
```

Important behavior:

- Escalations are optional during initial plan creation.
- If no charges are attached yet, the screen can show an empty state and no escalation rows.
- Save the plan first, attach charges later, and then return to configure escalations if the commercial terms require them.

## Create Plan - Save And List Confirmation

After completing Basic Information and Assign Customer, click `Save Plan` in the top-right corner.

Before saving, check:

- Plan Name is entered.
- Valid From is entered.
- The correct customer is selected in Assign Customer.
- Valid To is blank for an ongoing plan or set only when the agreement has a known end date.
- Attachments are added only if required by the business process.
- Escalations are not expected during first creation unless charges already exist and the UI allows escalation setup.

After saving, return to the Plans list and confirm:

- The plan appears in the table.
- Status is shown as `Active` when approved or active in the current setup.
- Customer column shows the assigned customer.
- Hierarchy column shows the hierarchy level and linked customer name.
- Time Period shows the Valid From date and blank or end date.
- Charges may show `0` until charges are attached.
- Escalations may show `0 Charges` until escalation configuration exists.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create a plan? | Create Plan - Overview |
| Where do I click to add a plan? | Create Plan - Overview |
| What should I enter in plan name and description? | Create Plan - Basic Information |
| Where do I assign a customer to a plan? | Create Plan - Assign Customer |
| Why can I not add escalations yet? | Create Plan - Escalations |
| How do I confirm the plan was created? | Create Plan - Save And List Confirmation |

## Create Fixed Unit Based Charge - Overview

Use this flow to create a file-driven charge where a selected report attribute or formula produces the billable base value, and the platform multiplies that base value by a configured unit amount.

Navigation path:

```text
Billing > Charges > Add a Charge
```

The Add a charge page is organized as a multi-section form. The left-side stepper shows completion status for each section. The main sections are:

- Basic Information
- Pricing
- Billing Cadence
- Conditions

The top-right action is `Save Charge`.

Example demo charge:

```text
Charge Name: ACME Fixed Unit Activation Fee With Controls
Pricing Type: Fixed Unit Based
Currency: INR
Attribute list: Daily CLP Transaction Report
Aggregation: Sum
Formula: activation_count - cancel_activation_count
Unit Amount: 2
Cadence: Recurring, Monthly, End of the period, 11 occurrences
Optional features: Percentage discount and minimum commitment
```

Important behavior:

- There is no `Base Charge` pricing type. Select `Fixed Unit Based` for this flow.
- In backend terms, this corresponds to `UNIT_AMOUNT_CHARGE`.
- The formula or selected attribute creates the base value. `Unit Amount` is the multiplier/rate applied to that base value.
- If the formula is invalid, the form can show validation such as `Expression cannot start or end with an operator`.

## Create Fixed Unit Based Charge - Basic Information

Use the Basic Information section to connect the charge to the customer, plan, item master, and validity period.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Charge Name | Yes | Display name of the charge shown in the Charges list, approval screens, and calculation context. | `ACME Fixed Unit Activation Fee With Controls` |
| Description | Optional | Business explanation of what the charge calculates. | `Monthly activation fee for ACME Payments India. Uses activation counts from the Daily CLP Transaction Report for April 2026 billing.` |
| Customer Name | Yes | Customer or hierarchy entity to which the charge belongs. | `ACME Payments Group` |
| Plan Name | Yes | Plan under which the charge is configured. | `ACME India Monthly Billing Plan` |
| Item Master | Yes | Billable item associated with the charge. | `UPI Transaction Processing` |
| Valid From | Yes | Date from which the charge is valid. | `01/04/2026` |
| Valid To | Optional | End date after which the charge should stop being used. Leave blank for ongoing charges. | blank |
| Attachments | Optional | Supporting agreement, rate card, or approval evidence. | skip unless available |

Recommended demo values:

```text
Charge Name: ACME Fixed Unit Activation Fee With Controls
Description: Monthly activation fee for ACME Payments India. Uses activation counts from the Daily CLP Transaction Report for April 2026 billing.
Customer Name: ACME Payments Group
Plan Name: ACME India Monthly Billing Plan
Item Master: UPI Transaction Processing
Valid From: 01/04/2026
Valid To: blank
Attachments: skip
```

Important behavior:

- Create the customer, item master, and plan first so all three dropdowns have valid values.
- Use the same ACME hierarchy names across charge examples so calculation, approval, and invoice examples can be tied together.

## Create Fixed Unit Based Charge - Pricing

Use the Pricing section to select the charge calculation method, source report, source attributes, formula, unit rate, and optional calculation controls.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Pricing Type | Yes | Calculation method used by the charge. | `Fixed Unit Based` |
| Currency | Yes | Currency of the calculated charge. | `INR` |
| Use attribute source as | Yes | Aggregation mode used over the selected source expression. | `Sum` |
| Set List to choose Attributes from | Yes | Source report or file schema whose uploaded data supplies attributes. | `Daily CLP Transaction Report` |
| Set Attribute Source | Yes | One or more attributes made available to the formula. | `activation_count`, `cancel_activation_count` |
| Formula | Yes when an expression is used | Expression built from selected attributes and functions. | `activation_count - cancel_activation_count` |
| Select Attribute | Optional helper | Inserts an allowed attribute into the formula builder. | `activation_count` |
| Select Function | Optional helper | Inserts an operator/function into the formula builder. | `-` |
| Unit Amount | Yes | Rate per calculated unit/base value. Must be greater than zero. | `2` |
| Features | Optional | Additional controls such as discount, commitment, or max amount. | add only when needed |

Recommended pricing setup for the complex demo:

```text
Pricing Type: Fixed Unit Based
Currency: INR
Use attribute source as: Sum
Set List to choose Attributes from: Daily CLP Transaction Report
Set Attribute Source: activation_count, cancel_activation_count
Formula: activation_count - cancel_activation_count
Unit Amount: 2
```

Meaning of the pricing fields:

- `Sum` aggregates the numeric formula result across eligible rows. Use this when the selected attributes are already count or amount columns.
- `Count` counts records. Use it only when each row itself represents one billable event and the selected expression is meant to count rows.
- `Set List to choose Attributes from` controls which report/file schema supplies available fields.
- `Set Attribute Source` controls which fields are available to the formula.
- `Formula` defines the base value before the unit rate is applied.
- `Unit Amount` is the per-unit rate, not the final charge amount.

Example calculation:

```text
activation_count = 18,000
cancel_activation_count = 500
Billable units = 18,000 - 500 = 17,500
Unit Amount = INR 2
Base calculated charge = 17,500 x 2 = INR 35,000
```

Formula guidance:

- Valid formula: `activation_count - cancel_activation_count`
- Valid formula: `activation_count + reload_count - cancel_reload_count`
- Avoid mixing incompatible meanings such as `activation_amount + activation_count` unless the business rule explicitly says to combine amount and count.
- Invalid formula: `activation_amount +`
- Invalid formula: `+ activation_count`

## Create Fixed Unit Based Charge - Optional Pricing Features

Use Features only when the commercial rule needs a discount, commitment, or cap. For a simple fixed-unit charge, these can be skipped.

Feature options visible from `Add Feature`:

| Feature | Required? | What it does | Example |
|---|---|---|---|
| Discount - Percentage Based | Optional | Reduces the calculated charge by a percentage. For recurring discounts, also provide schedule step, schedule subtype, occurrence count, and occurrence frequency. | `8%`, label `April activation promo`, step `1`, occurrence count `11`, occurrence frequency `Monthly` |
| Discount - Fixed Amount | Optional | Reduces the calculated charge by a fixed amount. | `2500`, label `One-time activation discount` |
| Minimum Commitment | Optional | Ensures the charge is not below a configured commitment amount for the relevant period. | `30000`, label `Monthly minimum activation fee` |
| Maximum Commitment | Optional | Adds an upper commitment control where supported by the business configuration. Confirm behavior before using for final examples. | `45000`, label `Monthly maximum commitment` |
| Max amount | Optional | Caps the charge amount for the configured period/frequency. Requires a start date. Do not add charge-level max amount when an active partner/customer-level max amount config already exists for the same partner. | `40000`, `INR`, `Monthly`, starting date `01/04/2026` |

Recommended feature setup for one rich demo:

```text
Discount: Percentage Based
Discount: 8
Discount Label: April activation promo
Discount schedule: Recurring
Discount step: 1
Discount schedule subtype: Occurrence
Discount occurrence count: 11
Discount occurrence frequency: Monthly

Minimum Commitment:
Commitment Price: 30000
Label: Monthly minimum activation fee
```

Feature calculation example:

```text
Base calculated charge = INR 35,000
8% discount = INR 2,800
After discount = INR 32,200
Minimum commitment = INR 30,000, so no top-up is needed
Final explained amount = INR 32,200
```

Cap example for explanation:

```text
If billable units were 25,000:
Base charge = 25,000 x 2 = INR 50,000
After 8% discount = INR 46,000
Max amount = INR 40,000
Final capped amount = INR 40,000
```

Important behavior:

- Features are optional and should be explained separately from the base formula.
- Adding too many features to the first baseline charge can make troubleshooting harder.
- If the exact business behavior of `Maximum Commitment` is not confirmed, show it as an available option but avoid using it in the primary calculation example.
- If a recurring discount is selected, fill the discount schedule fields. Missing discount step or occurrence data can block charge creation.
- If `Max amount` is selected, fill its starting date/valid-from field along with amount, currency, and frequency.
- If the customer or partner already has an active max amount config, the platform can reject a charge-level max amount with: `Active max charge config exists at partner level for this partner, cannot create charge-level config`.

## Create Fixed Unit Based Charge - Billing Cadence

Use Billing Cadence to decide whether the charge runs once or repeats.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Choose the cadence for this charge | Yes | Whether the charge is one-time or recurring. | `Recurring` |
| Step | Required for recurring | Interval multiplier. `1` with Monthly means every month. | `1` |
| Cadence | Required for recurring | Recurrence frequency. Dropdown values include Monthly, Quarterly, Half-yearly, and Yearly. | `Monthly` |
| Charge is counted on | Required for recurring | Whether charge recognition/calculation is tied to period start or period end. | `End of the period` |
| Charge ends on | Required for recurring | Whether recurrence ends by date or occurrence count. | `Occurrences` |
| Date When Charge Ends | Conditional | End date when `Date` is selected. | leave blank if using occurrences |
| Occurrences after which charge ends | Conditional | Number of recurrence cycles when `Occurrences` is selected. | `11` |

Recommended demo values:

```text
Choose the cadence for this charge: Recurring
Step: 1
Cadence: Monthly
Charge is counted on: End of the period
Charge ends on: Occurrences
Occurrences after which charge ends: 11
```

Important behavior:

- Use `End of the period` for file-driven transaction/report charges because the period's source data must exist before calculation.
- Use `One time` only for a charge that should apply once and not repeat.
- `Date` and `Occurrences` are alternative ways to stop future recurrence; do not use both.

## Create Fixed Unit Based Charge - Conditions

Use Conditions to filter which uploaded records are eligible before the formula and unit amount calculation run.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Set List to choose Attributes from | Optional unless filtering is needed | Source report/file schema whose attributes can be used in conditions. | `Daily CLP Transaction Report` |
| Add condition | Optional | Adds a condition row or rule. | click only if filtering is needed |
| Download Conditions | Optional | Downloads existing condition setup where available. | optional |

Recommended first recording:

```text
No conditions are applied
```

Use conditions in a separate recording or later example when the rule needs filtering, for example:

```text
status = ACTIVE
region = SOUTH
```

Important behavior:

- Conditions are optional for the UI flow, but required for correctness when only some uploaded rows should be billed.
- If no condition is applied, all eligible rows from the selected source can contribute to the calculation.
- A wrong condition can make the calculated charge zero by excluding all records.

## Create Fixed Unit Based Charge - Save And List Confirmation

After completing the relevant sections, click `Save Charge` in the top-right corner.

Before saving, check:

- Basic Information has Charge Name, Customer Name, Plan Name, Item Master, and Valid From.
- Pricing Type is `Fixed Unit Based`.
- Currency is selected.
- Attribute source list and attributes are selected.
- Formula is complete and does not start or end with an operator.
- Unit Amount is greater than zero.
- Billing Cadence is complete if the charge is recurring.
- Conditions are added only if the rule needs filtering.
- Optional features are added only when the commercial rule needs discount, commitment, or cap behavior.

After saving:

- Return to the Charges list and confirm the charge appears.
- Check the Charge Type column for `Fixed Unit Based`.
- Check the Plan, Customer, Item Master, Time Period, and Status columns.
- If maker-checker approval is enabled, the charge may require review before it becomes active or usable for calculation.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create a fixed unit charge? | Create Fixed Unit Based Charge - Overview |
| Which pricing type should I select for unit based billing? | Create Fixed Unit Based Charge - Pricing |
| What is Unit Amount? | Create Fixed Unit Based Charge - Pricing |
| What does Sum versus Count mean? | Create Fixed Unit Based Charge - Pricing |
| Where do I choose the source report or attributes? | Create Fixed Unit Based Charge - Pricing |
| Why does the formula show an operator error? | Create Fixed Unit Based Charge - Pricing |
| Are discount and max amount required? | Create Fixed Unit Based Charge - Optional Pricing Features |
| Where do I set Monthly recurring billing? | Create Fixed Unit Based Charge - Billing Cadence |
| Should I add conditions? | Create Fixed Unit Based Charge - Conditions |

## Create Fixed Percentage Charge - Overview

Use this flow when the charge is calculated as a percentage of a selected amount or value from uploaded/report data.

Do not duplicate the full Add Charge wizard for this flow. The Basic Information, Billing Cadence, Conditions, Save, and approval behavior are the same as the fixed-unit charge flow unless the screen shows a pricing-type-specific difference. The main difference is inside the Pricing section.

Navigation path:

```text
Billing > Charges > Add a Charge
```

Example demo charge:

```text
Charge Name: ACME MDR Percentage Fee
Pricing Type: Fixed Percentage
Currency: INR
Attribute list: Daily CLP Transaction Report
Aggregation: Sum
Formula: activation_amount - cancel_activation_amount
Percentage: 1.75
Cadence: Recurring, Monthly, End of the period, 11 occurrences
Optional features: skip for the main demo unless the business rule needs discount, commitment, or max amount
```

Important behavior:

- Fixed percentage is file-driven when the percentage is applied to uploaded/report attributes.
- The selected formula creates the eligible base amount. The configured percentage is then applied to that base amount.
- Use amount fields for percentage calculations. Avoid applying percentage to count fields unless the contract explicitly says to calculate a percentage of a count-derived value.

## Create Fixed Percentage Charge - Pricing

Use the Pricing section to select percentage pricing, source report, source amount attributes, formula, and percentage rate.

Fields visible or conceptually required in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Pricing Type | Yes | Calculation method used by the charge. | `Fixed Percentage` |
| Currency | Yes | Currency of the calculated charge. | `INR` |
| Use attribute source as | Yes | Aggregation mode used over the selected amount expression. | `Sum` |
| Set List to choose Attributes from | Yes | Source report or file schema whose uploaded data supplies amount fields. | `Daily CLP Transaction Report` |
| Set Attribute Source | Yes | Amount attributes made available to the formula. | `activation_amount`, `cancel_activation_amount` |
| Formula | Yes when an expression is used | Expression that produces the eligible base amount. | `activation_amount - cancel_activation_amount` |
| Percentage | Yes | Percentage rate applied to the base amount. Must be a valid percentage. | `1.75` |
| Features | Optional | Discount, commitment, or max amount controls. | skip for the main demo |

Recommended pricing setup:

```text
Pricing Type: Fixed Percentage
Currency: INR
Use attribute source as: Sum
Set List to choose Attributes from: Daily CLP Transaction Report
Set Attribute Source: activation_amount, cancel_activation_amount
Formula: activation_amount - cancel_activation_amount
Percentage: 1.75
```

Example calculation:

```text
activation_amount = INR 12,50,000
cancel_activation_amount = INR 50,000
Eligible base amount = 12,50,000 - 50,000 = INR 12,00,000
Percentage = 1.75%
Calculated charge = 12,00,000 x 1.75 / 100 = INR 21,000
```

Important behavior:

- `Sum` is the usual choice when aggregating monetary amount fields across rows.
- `Count` is usually not appropriate for fixed percentage because a percentage normally applies to a value amount, not to row count.
- Formula validation is the same as fixed-unit: do not start or end with an operator.
- Optional features follow the same caveats as fixed-unit. Recurring discount needs discount schedule fields, and charge-level max amount needs a start date and cannot conflict with an active partner/customer-level max amount.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create a fixed percentage charge? | Create Fixed Percentage Charge - Overview |
| What changes from fixed unit to fixed percentage? | Create Fixed Percentage Charge - Pricing |
| Which fields should I select for percentage pricing? | Create Fixed Percentage Charge - Pricing |
| How is a percentage charge calculated? | Create Fixed Percentage Charge - Pricing |
| Should I use Sum or Count for percentage pricing? | Create Fixed Percentage Charge - Pricing |

## Create Composite Charge - Overview

Use this flow when one charge should be built from other configured charges by using a formula. In the platform, business users often call this a `composite` charge.

Navigation path:

```text
Billing > Charges > Add a Charge
```

Example charge:

```text
Charge Name: ACME Composite Monthly Processing Fee
Pricing Type: Composite
Currency: INR
Customer Name: ACME Payments Group
Plan Name: ACME India Monthly Billing Plan
Item Master: UPI Transaction Processing
Valid From: 01/05/2026
Billing Cadence: Recurring
Step: 1
Cadence: Monthly
Charge is counted on: End of the period
Charge ends on: Occurrences
Occurrences after which charge ends: 3
Selected charge variables:
  ACME Volume Tiered Platform Fee
  ACME Adhoc Support Fee
Formula:
  sum( ACME_Adhoc_Support_Fee + ACME_Volume_Tiered_Platform_Fee )
```

Important behavior:

- Composite does not calculate from raw uploaded rows directly at the parent charge level. It calculates from referenced charges, constants, attributes, and formula logic.
- The selected child charges must already be valid charge configurations for the same customer or hierarchy context.
- Composite charge configuration approval is separate from later calculated-charge approval and invoice approval.
- `Fixed` is the simplest starting setup when the composite formula is combining existing charges directly.
- `Percentage` and `Tiered` are additional composite setup modes and should be used only when the pricing rule specifically needs them.

## Create Composite Charge - Basic Information

Use the same Add a Charge wizard used for other charge types.

Steps:

1. Open `Billing > Charges`.
2. Click `+ Add a Charge`.
3. Fill the `Basic Information` section.
4. Scroll to `Pricing`.

Fields in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Charge Name | Yes | User-facing name of the composite charge. | `ACME Composite Monthly Processing Fee` |
| Description | Recommended | Explains which child charges are being combined and why. | `Monthly composite fee combining support fee and platform fee for ACME Payments Group.` |
| Customer Name | Yes | Customer or hierarchy entity on which the composite charge is configured. | `ACME Payments Group` |
| Plan Name | Yes | Plan that owns the charge configuration. | `ACME India Monthly Billing Plan` |
| Item Master | Yes | Item classification for invoice line context. | `UPI Transaction Processing` |
| Valid From | Yes | Date from which the composite charge can start applying. | `01/05/2026` |
| Valid To | Optional | End date of the charge configuration. Leave blank for open-ended setup. | blank |
| Attachments | Optional | Supporting evidence or approval material. | internal approval note or pricing approval |

Recommended setup:

```text
Charge Name: ACME Composite Monthly Processing Fee
Description: Monthly composite fee combining support fee and platform fee for ACME Payments Group.
Customer Name: ACME Payments Group
Plan Name: ACME India Monthly Billing Plan
Item Master: UPI Transaction Processing
Valid From: 01/05/2026
Valid To: blank
```

## Create Composite Charge - Pricing

Use the Pricing section to choose `Composite`, select the composite setup mode, add dependent charges, and define the formula.

Fields in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Pricing Type | Yes | Charge calculation method. | `Composite` |
| Currency | Yes | Currency of the composite result. | `INR` |
| Setup for composite charge | Yes | Chooses how the composite logic is configured. | `Fixed`, `Percentage`, `Tiered` |
| Set Charge Variables | Yes | Selects the existing charges that will be referenced inside the composite formula. | `ACME Volume Tiered Platform Fee`, `ACME Adhoc Support Fee` |
| Formula | Yes | Expression used to combine the selected variables. | `sum( ACME_Adhoc_Support_Fee + ACME_Volume_Tiered_Platform_Fee )` |
| Select Attribute | Optional helper while composing formula | Inserts a selected variable alias into the expression builder. | selected charge alias |
| Select Function | Optional helper while composing formula | Inserts supported operators or functions into the expression builder. | `sum()`, `max()`, `min()`, `if()` |
| Selected charges will not be counted separately in the total calculation | Optional | Treats selected child charges as internal building blocks so they are not counted separately in the final total. | checked or unchecked depending on billing intent |
| MMC Ungrouping | Optional | Exposes the ungrouping behavior for MMC-style dependency handling where configured. | unchecked in the baseline example |
| Features | Optional | Adds discount, commitment, or max amount style controls on top of the composite result where the commercial rule requires them. | skip for the baseline example |

Formula helper functions:

- `and()`
- `if()`
- `max()`
- `min()`
- `or()`
- `sum()`
- arithmetic operators such as `+`, `-`, `*`, `/`
- brackets `(` and `)`

Recommended baseline setup:

```text
Pricing Type: Composite
Currency: INR
Setup for composite charge: Fixed
Set Charge Variables:
  ACME Volume Tiered Platform Fee
  ACME Adhoc Support Fee
Formula:
  sum( ACME_Adhoc_Support_Fee + ACME_Volume_Tiered_Platform_Fee )
Selected charges will not be counted separately in the total calculation: choose based on whether child charges should stay internal
MMC Ungrouping: leave unchecked unless the business rule specifically needs it
```

What the pricing fields mean:

- `Set Charge Variables` selects the existing charge configurations that the composite will reference as dependent charge variables.
- The UI converts charge names into formula-safe aliases such as `ACME_Adhoc_Support_Fee`.
- `Select Attribute` and `Select Function` are formula-builder helpers. They reduce manual typing and help build valid expressions.
- `Selected charges will not be counted separately in the total calculation` is the user-facing control for excluding referenced child charges from being billed separately in the total.
- `MMC Ungrouping` is a specialized composite option and should be used only when the billing rule explicitly needs it.

Formula validation behavior:

- The editor supports functions such as `sum()`, `max()`, `min()`, `if()`, `and()`, and `or()`.
- The editor validates bracket and function syntax immediately.
- A formula with incomplete brackets or function syntax is rejected.

Composite formula examples:

```text
sum( ACME_Adhoc_Support_Fee + ACME_Volume_Tiered_Platform_Fee )
```

```text
sum( ACME_Adhoc_Support_Fee + max( ACME_Progressive_Transaction_Fee2 , ACME_Volume_Tiered_Platform_Fee ) )
```

Important behavior:

- Selecting a child charge does not automatically make the formula valid. Every selected variable must be used correctly in the expression.
- Composite setup can fail later if the referenced child charges do not have compatible cadence mapping with the parent composite charge.
- Child charges do not need to be invoiced before the composite is configured, but they must be valid dependency candidates for the relevant cadence period.
- Keep the first composite flow simple. Add advanced nesting only after the baseline formula is working.

## Create Composite Charge - Billing Cadence

Composite charges use the same Billing Cadence section structure as other recurring charges, but cadence compatibility matters more because the parent charge must map cleanly to every referenced child charge.

Fields in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Choose the cadence for this charge | Yes | Whether the composite is one-time or recurring. | `Recurring` |
| Step | Required for recurring | Interval multiplier. | `1` |
| Cadence | Required for recurring | Recurrence frequency. | `Monthly` |
| Charge is counted on | Required for recurring | Whether calculation aligns to period start or end. | `End of the period` |
| Charge ends on | Required for recurring | Whether recurrence ends by date or by occurrence count. | `Occurrences` |
| Occurrences after which charge ends | Conditional | Number of cycles after which the recurring charge stops. | `3` |

Recommended demo setup:

```text
Choose the cadence for this charge: Recurring
Step: 1
Cadence: Monthly
Charge is counted on: End of the period
Charge ends on: Occurrences
Occurrences after which charge ends: 3
```

Cadence guidance for users:

- Same cadence between parent and child is the safest setup.
- If the child charge is more frequent than the parent, the setup can still work depending on the dependency behavior.
- If the child charge is less frequent than the parent, the composite can fail cadence validation.
- `Step` changes effective cadence. For example, monthly with step 3 behaves like a quarterly interval for dependency matching.

## Create Composite Charge - Save And Approval

After completing Basic Information, Pricing, and Billing Cadence, save the charge configuration.

Steps:

1. Review the selected charge variables and formula.
2. Confirm the billing cadence is compatible with the referenced child charges.
3. Leave Conditions unchanged if the section is disabled.
4. Click `Save Charge`.
5. Open `Billing > Approvals > Pending > Charges` if charge configuration approval is enabled.
6. Review and approve the composite charge configuration.

Important behavior:

- Composite charges are file-independent at the parent level.
- The parent composite charge does not use `file_schema_id` or `attribute_select`.
- If the Conditions section appears disabled, leave it as-is. The composite amount is driven by the formula and the referenced child charges, not by parent-level transaction filtering.
- Saving the composite charge completes only configuration setup. Later billing still depends on child charge calculation, calculated-charge approval, and invoice creation/approval.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create a composite charge from existing charges? | Create Composite Charge - Overview |
| Where do I select the child charges in a composite? | Create Composite Charge - Pricing |
| What formula functions are available in the composite editor? | Create Composite Charge - Pricing |
| What does `Selected charges will not be counted separately in the total calculation` mean? | Create Composite Charge - Pricing |
| What is MMC Ungrouping? | Create Composite Charge - Pricing |
| Why is my composite formula failing validation? | Create Composite Charge - Pricing |
| Does child charge cadence matter for a composite? | Create Composite Charge - Billing Cadence |
| Can a child charge be more frequent than the composite? | Create Composite Charge - Billing Cadence |

## Create Progressive Tiered Charge - Overview

Use this flow when a charge should apply slab rates progressively across usage or value bands. In the UI this is created from the Add a charge wizard by selecting `Progressive Tiered (Slab)`.

Navigation path:

```text
Billing > Charges > Add a Charge
```

Example demo charge:

```text
Charge Name: ACME Progressive Transaction Fee
Pricing Type: Progressive Tiered (Slab)
Currency: INR
Customer Name: ACME Payments Group
Plan Name: ACME India Monthly Billing Plan
Item Master: UPI Transaction Processing
Valid From: 01/04/2026
Hierarchy at which pricing is applied: Group
Reset Frequency: Monthly starting from 1 Apr 2026
Tiering: Define custom tiering
Tier basis: Unit Price
Slab currency: INR
Attribute source mode: Count
Source report: TSA GDV APAC Processing Report
Condition source: TSA GDV APAC Processing Report
Condition: issuer_name Is Not Null
```

Important behavior:

- Progressive tiered pricing is different from all-volume tiered pricing. Progressive pricing charges each portion of usage in the slab where that portion falls.
- Reset Frequency controls when slab accumulation resets. For monthly reset, April usage is accumulated inside the April cycle and starts fresh in the next monthly cycle.
- The hierarchy selection decides whose usage is accumulated for slab progression. In the demo, `Group` means the group-level billing entity is used for tier progression.
- Slab currency controls the currency used for slab threshold evaluation. If it differs from the charge currency, the platform may need FX conversion before and after slab calculation.

## Create Progressive Tiered Charge - Pricing

Use the Pricing section to define slab behavior, slab reset, source usage, and optional conditions.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Pricing Type | Yes | Calculation method for the charge. | `Progressive Tiered (Slab)` |
| Currency | Yes | Currency of the calculated charge. | `INR` |
| Hierarchy at which pricing is applied | Yes | Hierarchy level where slab accumulation is maintained. | `Group` |
| Reset Frequency | Yes | Frequency at which tier progression resets. | `Monthly Starting from 1 Apr 2026` |
| Choose from existing tiered based prices | Conditional | Reuses an existing tier configuration instead of defining new slabs. | select only if a valid reusable tier setup exists |
| Define custom tiering | Conditional | Creates new tiers in this charge setup. | selected for the demo |
| Tiering is based on | Yes | Type of value applied inside each slab. | `Unit Price` |
| From | Yes | Lower boundary of the slab. First row starts at `0`. | `0`, `10001`, `20001` |
| To | Required except final open-ended slab | Upper boundary of the slab. | `10000`, `20000`, blank for final slab |
| Unit Price / Percentage / Flat Pricing | Yes | Rate or amount for the slab, depending on selected tier basis. | `2`, `1.5`, `1` |
| Slab currency | Yes | Currency used for slab threshold evaluation. | `INR` |
| Use attribute source as | Yes | Whether usage is summed or counted before tiering. | `Count` |
| Set List to choose Attributes from | Yes | Source report/schema used for attributes. | `TSA GDV APAC Processing Report` |
| Set Attribute Source | Yes | Attribute used as the source value where applicable. | select the transaction/amount/count field used by the rule |
| Features | Optional | Discount, commitment, or max amount controls if the commercial rule needs them. | skip for baseline demo |

Recommended tier setup:

```text
Tier basis: Unit Price
Tier 1: From 0 to 10000, Unit Price 2
Tier 2: From 10001 to 20000, Unit Price 1.5
Tier 3: From 20001 to blank, Unit Price 1
Slab currency: INR
Use attribute source as: Count
Source report: TSA GDV APAC Processing Report
```

Meaning of the pricing fields:

- `Define custom tiering` should be used when creating a new slab schedule for this charge.
- `Choose from existing tiered based prices` should be used only when reusing an existing tier schedule. The reused setup must be compatible with hierarchy, reset frequency, and slab currency.
- `Unit Price` means each consumed unit in a slab is multiplied by that slab's unit rate.
- `Percentage` means each consumed amount/value in a slab is multiplied by that slab's percentage.
- `Flat Pricing` means the configured flat amount for the applicable slab behavior is used.
- `Count` is appropriate when rows/events are the usage basis.
- `Sum` is appropriate when a numeric amount or quantity field should be aggregated before slab calculation.

Example progressive calculation from the demo tiers:

```text
Eligible April usage = 25,000 transactions
Prior April cycle usage = 0

Tier 1: 10,000 x INR 2 = INR 20,000
Tier 2: 10,000 x INR 1.5 = INR 15,000
Tier 3: 5,000 x INR 1 = INR 5,000

Estimated charge = INR 40,000
```

If the same monthly cycle had already consumed 8,000 transactions before this file:

```text
Current file usage = 25,000
Tier 1 remaining capacity = 10,000 - 8,000 = 2,000
Tier 1 charge = 2,000 x INR 2 = INR 4,000
Tier 2 charge = 10,000 x INR 1.5 = INR 15,000
Tier 3 charge = 13,000 x INR 1 = INR 13,000

Estimated charge = INR 32,000
```

Important behavior:

- Tier boundaries must be continuous. The next `From` should follow the previous `To`, for example `10000` then `10001`.
- Only the final tier should be open-ended.
- Reset Frequency and start date are not cosmetic fields; they create the tier cycle used for accumulation.
- If the expected calculated amount looks wrong, check prior consumption in the same reset cycle before changing rates.

## Create Progressive Tiered Charge - Conditions And Save

Use Conditions to restrict which uploaded records contribute to slab usage.

Steps:

1. Open the `Conditions` section.
2. Select `Set List to choose Attributes from`, for example `TSA GDV APAC Processing Report`.
3. Click `Add condition`.
4. Choose the field, for example `issuer_name`.
5. Choose the operator, for example `Is Not Null`.
6. Enter a value only when the selected operator needs one.
7. Click `Save Charge`.
8. Go to `Billing > Approvals > Pending > Charges` if maker-checker approval is enabled.
9. Review and approve the created charge configuration.

Condition builder values visible in the UI:

| UI element | Examples shown |
|---|---|
| Field dropdown | `channel`, `issuer_name`, `product_type`, `program_type`, `transaction_code`, `transaction_type` |
| Operator dropdown | `Equals`, `In`, `Is Not Null`, `Is Null`, `Like`, `Not Equals` |
| Value field | Required for operators such as `Equals`, `In`, `Like`, and `Not Equals`; not required for null checks. |

Important behavior:

- No condition means all eligible rows from the selected source report can contribute to slab usage.
- A condition such as `issuer_name Is Not Null` filters out records where the selected field is missing.
- `Download Conditions` can be used when the user needs to inspect or preserve the configured condition rules.
- Charge configuration approval is only the first approval gate. Calculated charge approval and invoice approval happen later in their respective screens.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create a progressive slab charge? | Create Progressive Tiered Charge - Overview |
| What does reset frequency do in slab pricing? | Create Progressive Tiered Charge - Pricing |
| Should I choose existing tiered prices or define custom tiering? | Create Progressive Tiered Charge - Pricing |
| What is slab currency? | Create Progressive Tiered Charge - Pricing |
| What does Count versus Sum mean for progressive tiering? | Create Progressive Tiered Charge - Pricing |
| How do I add a condition to a tiered charge? | Create Progressive Tiered Charge - Conditions And Save |
| Is charge approval the same as invoice approval? | Create Progressive Tiered Charge - Conditions And Save |

## Create Flat/Volume Tiered Charge - Overview

Use this flow when the full aggregated value or volume should select one pricing band, and that matched band decides the charge. This is different from `Progressive Tiered (Slab)`, where each portion of usage can be charged in a different slab.

Navigation path:

```text
Billing > Charges > Add a Charge
```

Example charge:

```text
Charge Name: ACME Volume Tiered Platform Fee
Pricing Type: Flat/Volume Tiered
Range charge is based on: Flat Pricing
Currency: INR
Customer Name: ACME Payments Group
Plan Name: ACME India Monthly Billing Plan
Item Master: UPI Transaction Processing
Valid From: 01/05/2026
Billing Cadence: One time
Source report: TSA GDV APAC Processing Report
Aggregation: Sum
Flat band: 0 - 10,000 = INR 5,000
```

Important behavior:

- `Flat/Volume Tiered` is range-style pricing. The evaluated amount is matched to one range.
- With `Flat Pricing`, the matched range returns the configured flat amount.
- With `Percentage`, the matched range applies a percentage to the evaluated amount.
- With `Unit Price`, the matched range multiplies the evaluated amount by the matched unit price.
- This charge can still follow the same charge configuration approval, calculated-charge approval, invoice creation, and invoice approval lifecycle as other file-driven charges.

## Create Flat/Volume Tiered Charge - Basic Information

Steps:

1. Open `Billing > Charges`.
2. Click `+ Add a Charge`.
3. Fill `Basic Information`.
4. Continue to `Pricing`.

Example fields:

| Field | Required | What it means | Example |
|---|---|---|---|
| Charge Name | Yes | User-facing configured charge name. | `ACME Volume Tiered Platform Fee` |
| Description | Recommended | Explains the commercial intent of the volume-band fee. | `Monthly platform fee for ACME Payments Group based on May 2026 transaction volume band.` |
| Customer Name | Yes | Customer or hierarchy entity where the charge is configured. | `ACME Payments Group` |
| Plan Name | Yes | Plan that owns the charge configuration. | `ACME India Monthly Billing Plan` |
| Item Master | Yes | Item classification used for invoice line context. | `UPI Transaction Processing` |
| Valid From | Yes | First date from which the charge can apply. | `01/05/2026` |
| Valid To | Optional | End date for the charge configuration. Leave blank for open-ended validity. | blank |
| Attachments | Optional | Supporting files for approval evidence. | contract note or approval email |

## Create Flat/Volume Tiered Charge - Pricing

Use the Pricing section to choose the range charge type, define bands, and select the source data used to evaluate the band.

Fields visible in this section:

| Field | Required | What it means | Example |
|---|---|---|---|
| Pricing Type | Yes | Calculation method for the charge. | `Flat/Volume Tiered` |
| Currency | Yes | Currency of the calculated charge. | `INR` |
| Range charge is based on | Yes | Determines how the matched range calculates the amount. | `Flat Pricing` |
| Percentage | Conditional | Matched range charges a percentage of the evaluated value. | Use for percentage-band rules |
| Unit Price | Conditional | Matched range charges evaluated value x unit price. | Use for per-unit band rules |
| Flat Pricing | Conditional | Matched range charges a fixed flat amount. | Use for band-based fixed platform fee |
| From | Yes | Lower boundary of the range. First row starts at `0`. | `0` |
| To | Required except final open-ended range | Upper boundary of the range. | `10000` |
| Flat Rate | Required for Flat Pricing | Fixed amount charged when the evaluated amount falls in this range. | `5000` |
| Add Tier | Optional | Adds another range row. | Use when multiple bands are needed |
| Use attribute source as | Yes | Whether source records are summed or counted before range matching. | `Sum` |
| Sum | Conditional | Aggregates a numeric source attribute before matching the range. | Use for amount, quantity, or volume fields |
| Count | Conditional | Counts eligible records before matching the range. | Use for transaction/event-count rules |
| Set List to choose Attributes from | Yes | Source report/schema used for source attributes. | `TSA GDV APAC Processing Report` |
| Set Attribute Source | Yes | Source attribute to sum or count for range evaluation. | select the eligible amount/count field |
| Features | Optional | Discount, commitment, max amount, or escalation-style controls if needed. | skip for a baseline band demo |

Example flat range setup:

```text
Pricing Type: Flat/Volume Tiered
Range charge is based on: Flat Pricing
Currency: INR
From: 0
To: 10000
Flat Rate: 5000
Use attribute source as: Sum
Source report: TSA GDV APAC Processing Report
```

Calculation meaning:

```text
Evaluated amount = 8,500
Matched range = 0 - 10,000
Flat Rate for matched range = INR 5,000

Calculated charge = INR 5,000
```

Important behavior:

- For Flat Pricing, do not multiply the evaluated amount by the flat rate. The flat rate is the charge amount for the matched range.
- Range tiers must be continuous and non-overlapping. For example, after `0 - 10000`, the next `From` should be `10001`.
- Only the final range should be left open-ended.
- Use `Sum` when the selected attribute is a numeric amount or volume. Use `Count` when the number of eligible records is the range basis.
- If no condition is added, all eligible records from the selected source report can contribute to the evaluated amount.

## Create Flat/Volume Tiered Charge - Billing Cadence And Conditions

Billing Cadence uses the same cadence contract as other charge types.

Fields visible in Billing Cadence:

| Field | Required | What it means | Example |
|---|---|---|---|
| Choose the cadence for this charge | Yes | Whether the charge applies once or repeats. | `One time` |
| Recurring | Conditional | Use when this band rule should run repeatedly. | Monthly platform fee |
| Step | Required for recurring | Interval multiplier. `1` with Monthly means every month. | `1` |
| Cadence | Required for recurring | Recurrence frequency. Dropdown values include Monthly, Quarterly, Half-yearly, and Yearly. | `Monthly` |
| Charge is counted on | Required for recurring | Whether charge recognition/calculation is tied to period start or period end. | `End of the period` |
| Charge ends on | Required for recurring | Whether recurrence ends by date or occurrence count. | `Occurrences` |

Conditions section:

| UI element | What it does |
|---|---|
| Set List to choose Attributes from | Selects the source report/schema for condition fields. |
| Add condition | Adds a filter before records contribute to the evaluated range amount. |
| Download Conditions | Downloads configured condition rules when enabled. |
| Clear | Clears the selected source/condition setup. |

Important behavior:

- Use `One time` for a one-period band charge.
- Use recurring cadence when the same band schedule should apply every month/quarter/year.
- Add conditions only when the band should evaluate a subset of source rows, for example successful transactions only.

## Create Flat/Volume Tiered Charge - Approval, Calculation, Invoice

After saving the charge, the flow follows the common billing lifecycle.

Steps:

1. Click `Save Charge`.
2. Confirm the charge appears on the Charges list as `Pending Approval`.
3. Open `Billing > Approvals > Pending > Charges`.
4. Click `Review` for the charge.
5. Review approval history and changed sections.
6. Approve or reject the charge configuration.
7. Open `Billing > Billing Calculations`.
8. Select the billing month.
9. Find the calculated charge under `All Charges`.
10. Approve the calculated charge from the row action menu.
11. Confirm it appears under `Approved Charges`.
12. Select the approved charge and create an invoice.
13. Open `Billing > Invoices` and complete invoice approval if enabled.

Example lifecycle values:

```text
Calculated charge: ACME Volume Tiered Platform Fee
Billing month: May 2026
Calculated amount: INR 5,000
Calculated-charge status before approval: Draft
Calculated-charge status after approval workflow: Approved
Invoice status after creation: Pending Invoice Approval
Invoice status after invoice approval: Invoiced
```

Important behavior:

- Charge configuration approval is not the same as calculated-charge approval.
- Calculated-charge approval is not the same as invoice approval.
- The Invoices page can show the flat/volume tiered charge as an invoice line with charge amount, exchange rate, and billing amount.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create a flat or volume tiered charge? | Create Flat/Volume Tiered Charge - Overview |
| What does Flat Pricing mean in Flat/Volume Tiered? | Create Flat/Volume Tiered Charge - Pricing |
| Should I choose Sum or Count? | Create Flat/Volume Tiered Charge - Pricing |
| Is Flat/Volume Tiered progressive? | Create Flat/Volume Tiered Charge - Overview |
| Why is the calculated amount INR 5,000? | Create Flat/Volume Tiered Charge - Pricing |
| What approvals happen after saving? | Create Flat/Volume Tiered Charge - Approval, Calculation, Invoice |

## Upload Transaction File - Overview

Use this flow when a file-driven charge needs transaction, usage, FX, or other report data before calculation.

Navigation path:

```text
Billing > Transactions Upload
```

The Transactions Upload page has two main tabs:

- `Files`: shows uploaded files, processing status, rejected reason, upload status, uploader, date, and row counts.
- `Pending Approval`: shows uploaded files waiting for approval when maker-checker is enabled.

The top-right action is `New Upload`.

Important behavior:

- File upload approval is separate from charge configuration approval and calculated charge approval.
- The number of approval levels is configurable, so a file may need one or more approvers before processing continues.
- A file can be uploaded successfully but still wait in `Pending Approval`.
- A file can reach `Transformation Success` but still not be fully billable until charge processing reaches `Charges Processed`.

## Upload Transaction File - New Upload Modal

Use the `Transaction Upload Report` modal to choose the event period, file type, schema, and file.

Fields visible in this modal:

| Field | Required | What it means | Example |
|---|---|---|---|
| Year | Yes | Event or reporting year represented by the uploaded file. | `2026` |
| Month | Yes | Event or reporting month represented by the uploaded file. | `April` |
| Choose File Type | Yes | Upload category. Controls which schemas are available. | `Billing` |
| File Schema | Yes | Report/schema definition used to validate and interpret the file. | `TSA GDV APAC Processing Report` |
| File upload area | Yes | File to upload. The UI supports CSV, XLS, and XLSX files. | `TSA GDV APAC Processing Report_inr.xlsx` |
| Submit | Yes | Creates the upload record and starts the configured approval/processing path. | Click after file is attached |

File type dropdown values visible in the UI:

- Billing
- Daily
- FX
- Ignorance

Example file schema values visible in the UI:

- TSA GDV APAC Processing Report
- Transaction Summary Processing Report (CLP + International)
- Forever New Sapna Outlet Report

Recommended demo setup:

```text
Year: 2026
Month: April
Choose File Type: Billing
File Schema: TSA GDV APAC Processing Report
Uploaded file: TSA GDV APAC Processing Report_inr.xlsx
```

Important behavior:

- Select `File Type` before `File Schema`; the schema dropdown depends on the file type.
- The selected month and year decide which billing period receives downstream calculated charges.
- Use the same schema that the charge pricing section uses for attribute source fields.
- The `Submit` button remains disabled until required fields and file attachment are complete.

## Upload Transaction File - Approval And Status Check

After submitting the upload, check both tabs.

Recommended navigation:

```text
Billing > Transactions Upload > Files
Billing > Transactions Upload > Pending Approval
```

On the `Files` tab, review:

| Column | What to check |
|---|---|
| Reporting Period | Month/year used for billing calculation. |
| File Name | Uploaded file identity. |
| File Schema & Type | Schema and file type selected during upload. |
| Status | Current processing or approval state. |
| Rejected Reason | Reason if the file was rejected. |
| Upload Status | Row count or success/failure count. |
| Uploaded by & date | Maker and upload timestamp context. |
| Action | Row-specific actions where available. |

On the `Pending Approval` tab:

1. Select the file checkbox.
2. Use the bottom action bar.
3. Click `Approve` to allow the file to continue.
4. Click `Reject` if the file, period, schema, or business context is wrong.
5. Return to the `Files` tab and verify the status.

Status meanings users commonly ask about:

| UI status | What it means | Next action |
|---|---|---|
| Pending Approval | File is uploaded but waiting for configured approval. | Approver must approve or reject. |
| Transformation Success | File rows were transformed into usable data. | Wait for or trigger charge processing if needed. |
| Charges Processed | File-driven charge processing has completed. | Review calculated charges in Billing Calculations. |
| Transformation Failed | Row values or transformation rules failed. | Correct data/schema and re-upload or reprocess. |
| Header Validation Failed | Uploaded columns do not match expected schema headers. | Correct file headers or select the right schema. |

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I upload a transaction file? | Upload Transaction File - New Upload Modal |
| Which file type should I select? | Upload Transaction File - New Upload Modal |
| Why is my upload waiting? | Upload Transaction File - Approval And Status Check |
| Where do I approve an uploaded file? | Upload Transaction File - Approval And Status Check |
| What does Charges Processed mean? | Upload Transaction File - Approval And Status Check |

## Create Adhoc Charge - Overview

Use this flow when the user needs a configured charge on a plan, but the actual amount will be supplied later by a user during billing calculation.

Navigation path:

```text
Billing > Charges > Add a Charge
```

Important behavior:

- The UI pricing type is `Adhoc`; the backend charge type is `PENDING_INPUT_CHARGE`.
- Adhoc is different from `+ Add Manual Charge`. Adhoc starts as a charge configuration under a customer, plan, item master, validity period, and cadence.
- The amount is not entered during charge setup. The UI shows the amount field as disabled, and backend validation does not allow amount in the charge config.
- File schema, attribute source, formula, tiers, and conditions are not used for the adhoc amount.
- After the charge config is approved, the amount is supplied from `Billing > Billing Calculations > Pending Charges`.

## Create Adhoc Charge - Basic Information

Steps:

1. Open `Billing > Charges`.
2. Click `+ Add a Charge`.
3. Fill `Basic Information`.
4. Continue to `Pricing`.

Example fields:

| Field | Required | What it means | Example |
|---|---|---|---|
| Charge Name | Yes | User-facing configured charge name. | `ACME Adhoc Support Fee` |
| Description | Recommended | Business context for why the pending input charge exists. | `One-time operational support fee for April 2026, amount to be entered later through pending input.` |
| Customer Name | Yes | Customer or hierarchy entity where the charge is configured. | `ACME Payments Group` |
| Plan Name | Yes | Plan that owns the charge configuration. | `ACME India Monthly Billing Plan` |
| Item Master | Yes | Invoice item classification for the eventual charge line. | `UPI Transaction Processing` |
| Valid From | Yes | First date from which the configured charge can become active. | `01/05/2026` |
| Valid To | Optional | End date for the charge configuration. Leave blank for open-ended validity. | blank |
| Attachments | Optional | Supporting files for approval evidence. | contract note or approval email |

## Create Adhoc Charge - Pricing, Cadence, Conditions

Pricing section:

| UI element | Value to use | Meaning |
|---|---|---|
| Pricing Type | `Adhoc` | Creates a pending-input charge configuration. |
| Currency | `INR` | Currency for the later user-entered amount. |
| Amount | Disabled | Amount is entered later in Billing Calculations, not here. |

Billing cadence section:

| UI element | Required | What it means | Example |
|---|---|---|---|
| Choose the cadence for this charge | Yes | Whether the adhoc charge applies once or repeats. | `One time` for a single support fee, `Recurring` for a monthly input-backed fee |
| Step | Required for recurring | Interval multiplier. `1` with Monthly means every month. | `1` |
| Cadence | Required for recurring | Recurrence frequency. Dropdown values include Monthly, Quarterly, Half-yearly, and Yearly. | `Monthly` |
| Charge is counted on | Required for recurring | Whether charge recognition/calculation is tied to period start or period end. | `End of the period` |
| Charge ends on | Required for recurring | Whether recurrence ends by date or occurrence count. | `Occurrences` |
| End date | Conditional | Last date when `Date` is selected under `Charge ends on`. | `31/03/2027` |
| Occurrences after which charge ends | Conditional | Number of recurrence cycles when `Occurrences` is selected. | `11` |

Conditions section:

| UI element | Behavior for adhoc |
|---|---|
| Attribute Source | Disabled for this adhoc flow. |
| Clear | Disabled. |
| Download Conditions | Disabled. |

Important behavior:

- Choose `One time` when the charge is a single support fee, correction, onboarding fee, or other one-period amount.
- Choose `Recurring` only when the same configured obligation recurs and the amount may need to be supplied for each active period.
- For recurring adhoc, each active cadence period can require its own user-provided amount before the calculated charge can move forward.
- `Date` and `Occurrences` are alternative ways to stop future recurrence; do not use both.
- Do not try to use transaction attributes, conditions, or formula logic to calculate the amount. Use another pricing type if the amount should be calculated from data.

## Create Adhoc Charge - Submit And Charge Config Approval

Steps:

1. Click `Save Charge`.
2. Confirm the toast such as `Charge create request submitted for approval`.
3. Open `Billing > Approvals`.
4. Select `Pending`.
5. Select secondary tab `Charges`.
6. Search for the charge if needed.
7. Click `Review`.
8. Review the approval history and changed sections.
9. Add a comment if needed.
10. Click `Approve` or `Reject`.

Approval page details:

| UI area | What to check |
|---|---|
| Request Type | Should show `Create` for a new adhoc charge. |
| Requested by and on | Maker and submission timestamp. |
| Approval History drawer | Shows maker completed and checker approval levels. |
| Details changed | Basic information, cadence, effective date, and pricing changes. |
| Comment | Optional for approval, required for rejection in the shown UI. |
| Attach files | Optional supporting files, up to the UI limit shown. |

After approval, the charge configuration is active enough to move into the billing calculation pending-input flow. This approval does not approve the calculated charge amount and does not create an invoice.

## Create Adhoc Charge - Add Pending Input Amount

Use this step when the approved adhoc charge appears in Billing Calculations as a pending charge.

Navigation path:

```text
Billing > Billing Calculations > Pending Charges
```

Steps:

1. Open `Billing > Billing Calculations`.
2. Select the billing month, for example `May 2026`.
3. Open the `Pending Charges` tab.
4. Find the adhoc charge row.
5. Open the row action menu.
6. Click `Add`.
7. Enter the amount in the `Add charge value` modal.
8. Add a short comment if useful.
9. Click `ADD`.
10. Confirm the toast such as `Charge updated successfully`.

Pending charge details:

| UI element | Meaning | Example |
|---|---|---|
| Pending Reason | Why the charge is not calculated yet. | `Pending Calculation` |
| Details | Explanation shown by the UI. | `Charge not yet calculated for this period` |
| Time Period | Period where input is needed. | `01-05-2026` to `31-05-2026` |
| Actions | Available operations for the pending row. | `Add`, `Ignore` |

Add charge value modal:

| Field | Required | What it means | Example |
|---|---|---|---|
| Amount | Yes | User-provided adhoc amount for this billing period. | `180` |
| Comment | Optional | Short reason or correction note. | `Initial support amount for May 2026` |

Backend-grounded behavior:

- The amount must be greater than zero.
- Submitting the amount creates a draft calculated charge for the selected period.
- The draft calculated charge enters calculated-charge approval.
- The charge can then be found under `All Charges`, usually with status `Draft` until approval starts.

## Create Adhoc Charge - Reprocess Reject And Correct Amount

Use this when an entered adhoc amount is wrong and should be corrected instead of finally rejected.

Steps:

1. Open `Billing > Billing Calculations`.
2. Use `All Charges` for the same billing month.
3. Find the adhoc calculated charge row.
4. Open the row action menu.
5. Click `Reprocess Reject`.
6. In the `Reprocess Reject` drawer, review the selected charge and amount.
7. Enter a required comment explaining the correction.
8. Click `Reprocess Reject`.
9. Confirm the success toast.
10. Go back to `Pending Charges`.
11. Use `Add` again and enter the corrected amount.

Correction example:

```text
Initial amount entered = INR 180
Reprocess Reject comment = update amount to 240
Corrected amount entered = INR 240
Pending input comment = updated the amount to 240
Final adhoc calculated charge = INR 240
```

Important behavior:

- `Reprocess Reject` is not the same as `Final Reject`.
- Reprocess reject sends the period back to a pending-input or correction state so the amount can be supplied again.
- The reject action itself can require approval depending on the configured workflow.
- A pending reject workflow can temporarily remove the line from the normal pending-charge view until the workflow is completed.

## Create Adhoc Charge - Approve Amount And Bulk Invoice

After the corrected or final amount is added, approve the calculated charge before invoice creation.

Steps:

1. Open `Billing > Billing Calculations`.
2. Open `All Charges` or `Pending Approval`.
3. Find the adhoc calculated charge.
4. Use the row action menu and click `Approve`.
5. Review the `Approve Charges` drawer.
6. Add approval reason if needed.
7. Click `Approve`.
8. Use `View approval status` to confirm every configured checker level is complete.
9. Open `Approved Charges`.
10. Expand the billing customer row if needed.
11. Select the approved adhoc charge and any other eligible approved lines.
12. Click `Create Invoice`.
13. If the dropdown appears, choose `Bulk Invoice`.
14. Complete configured invoice fields in the `Create Invoices` modal.
15. Click `Create Invoices`.
16. Open `Billing > Invoices` and complete invoice approval.

Bulk invoice example:

```text
Approved adhoc charge = INR 240
Approved credit note = INR -200
Selected lines = 2
Bulk invoice total = INR 40
Invoice status after creation = Pending Invoice Approval
Invoice status after approval = Invoiced
```

Important behavior:

- Calculated-charge approval is separate from charge configuration approval.
- Invoice approval is a third approval gate after invoice creation.
- Bulk invoice can combine multiple selected approved charge or credit note lines where the UI allows them.
- The invoice list can show expanded charge lines with charge amount, exchange rate, and billing amount.
- The invoice row action menu can include `Review`, `Add waiver`, `Edit`, and `View Invoice Details` depending on status and permissions.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| Why is amount disabled while creating an adhoc charge? | Create Adhoc Charge - Pricing, Cadence, Conditions |
| Where do I enter the adhoc amount? | Create Adhoc Charge - Add Pending Input Amount |
| I entered the wrong adhoc amount. What should I do? | Create Adhoc Charge - Reprocess Reject And Correct Amount |
| Is adhoc the same as manual charge? | Create Adhoc Charge - Overview |
| Can I invoice adhoc with a credit note? | Create Adhoc Charge - Approve Amount And Bulk Invoice |

## Add Manual Charge - Overview

Use this flow when the user needs to enter a one-time billing amount directly in Billing Calculations instead of calculating it from a charge configuration and uploaded transaction file.

Navigation path:

```text
Billing > Billing Calculations
```

Important behavior:

- Manual charge is created from the `Billing Calculations` page using `+ Add Manual Charge`.
- It creates a calculated charge row for the selected billing period.
- It needs calculated-charge approval before invoice creation.
- It can be affected by partner-level max amount caps before invoicing.

## Add Manual Charge - Create The Charge

Steps:

1. Open `Billing > Billing Calculations`.
2. Select the billing month, for example `April 2026`.
3. Click `+ Add Manual Charge`.
4. Fill the `Add Manual Charge` modal.
5. Click `Save`.
6. Verify the new row appears in Billing Calculations.

Fields in the `Add Manual Charge` modal:

| Field | Required | What it means | Example |
|---|---|---|---|
| Charge Name | Yes | User-facing name for the manual billing row. | `ACME Manual Adjustment Charge` |
| Description | Optional | Business reason or context for the manual charge. | `One-time operational adjustment for April 2026 billing cycle.` |
| Customer Name | Yes | Billing customer or hierarchy entity receiving the charge. | `ACME Payments Group` |
| Item Master | Yes | Item classification used for the invoice line. | `UPI Transaction Processing` |
| Year | Yes | Billing year for the manual charge. | `2026` |
| Month | Yes | Billing month for the manual charge. | `April` |
| Currency | Yes | Currency of the manual amount. | `INR` |
| Amount | Yes | Direct amount entered by the user. | `5000` |

Example:

```text
Charge Name = ACME Manual Adjustment Charge
Customer = ACME Payments Group
Item Master = UPI Transaction Processing
Billing Period = April 2026
Currency = INR
Amount = 5,000

Manual calculated charge amount = INR 5,000
```

Validation and calculation notes:

- Charge name cannot be blank.
- Amount must be greater than zero.
- Description is optional but should explain why the direct manual charge is needed.
- Final invoice outcome can still change because of cap, waiver, FX, or invoice approval state.

## Add Manual Charge - Approve Or Reject The Manual Charge

After saving, the manual charge appears as a calculated charge in Billing Calculations. It must be approved before invoice creation.

Steps:

1. Stay on `Billing > Billing Calculations`.
2. Open `All Charges` or `Pending Approval`.
3. Search for the manual charge if needed.
4. Open the row action menu.
5. Use `Approve`, `Final Reject`, `Reprocess Reject`, `View Calculation`, or `View approval status` as appropriate.
6. If approving, review the `Approve Charges` drawer.
7. Add approval reason if needed.
8. Click `Approve`.
9. Use `View approval status` to confirm each configured maker-checker level is complete.

Approval drawer details visible in the UI:

| UI area | What to check |
|---|---|
| Selected charge summary | Charge name, customer name, and final amount. |
| Approval Progress | Maker and checker levels configured for the tenant. |
| Approval Reason | Optional comment area for approval evidence. |
| Attach files | Optional supporting files when policy requires evidence. |

Important behavior:

- Approval levels are configurable; the charge is not fully approved until every required checker level is complete.
- A newly saved manual charge can appear as `Draft` or move through approval states depending on tenant setup.
- `Final Reject` should be used when the manual charge should not continue.
- `Reprocess Reject` should be used only when the flow expects correction and reprocessing rather than final cancellation.
- Manual charge approval is calculated-charge approval, not invoice approval.

## Create Invoice From Approved Charges - Overview

Use this flow after calculated charges have been approved in Billing Calculations.

Navigation path:

```text
Billing > Billing Calculations > Approved Charges
```

Important behavior:

- Invoice creation starts from `Approved Charges`, not directly from the `Invoices` page.
- Calculated charge approval is not the same as invoice approval.
- Creating an invoice moves selected charges into invoice workflow.
- The created invoice normally appears as `Pending Invoice Approval` until invoice approval is completed.

## Create Invoice From Approved Charges - Select Charges

Use the Billing Calculations page to select the billing period and approved charge rows.

Steps:

1. Open `Billing > Billing Calculations`.
2. Use the month picker to select the billing month, for example `April 2026`.
3. Open the `Approved Charges` tab.
4. Choose `Customer View` or `Charge View`.
5. Search by customer or charge if needed.
6. Expand the billing customer row if the view groups charges by customer.
7. Select one or more approved charge rows.
8. Click `Create Invoice`.

Visible columns in the approved charge selection area:

| Column | What it means |
|---|---|
| Billing Customer Name | Customer/entity that will receive the invoice. |
| # Charges | Number of approved charges under the grouped customer row. |
| Charge Amount | Total approved amount for the grouped row. |
| Last Approved Date | Latest approval date for the approved charge group. |
| Charge Name | Calculated charge selected into invoice. |
| Customer Name | Customer tied to the calculated charge. |
| Item | Item master used for invoice line context. |
| Charge Type | Pricing type that produced the charge. |
| Original Amount | Amount before invoice-level conversion or adjustment. |
| Billing Amount | Amount used for invoice billing. |

Important behavior:

- `Create Invoice` is disabled until at least one eligible approved charge row is selected.
- Use the same billing month as the calculated charge period.
- If the expected charge is missing, check `All Charges`, `Pending Charges`, and `Pending Approval` before assuming calculation failed.
- Do not mix unrelated billing periods in one invoice run.

## Create Invoice From Approved Charges - Create Invoices Modal

After selecting charges, click `Create Invoice` to open the `Create Invoices` modal.

Fields visible or expected in this modal:

| Field | Required | What it means | Example |
|---|---|---|---|
| Configured invoice fields | Depends on tenant setup | Dynamic invoice metadata configured for the tenant, such as posting date, due date, description, PO number, notes, or custom fields. | `Testing` field shown as optional in the demo |
| Create Invoices | Yes | Creates invoice batch for the selected charge rows. | Click after required fields are complete |

Important behavior:

- The modal fields can differ by tenant because invoice field configuration is dynamic.
- The UI may show optional fields; required fields must be completed before invoice creation.
- Successful creation shows a confirmation such as `Invoice created successfully`.
- After creation, go to `Billing > Invoices` to review and approve the invoice.

## Approve Invoice - Overview

Use this flow to finalize an invoice after it has been created from approved charges.

Navigation path:

```text
Billing > Invoices
```

The Invoices page shows invoice batches with customer, account code, reference ID, invoice number, posting date, due date, total amount, status, and actions.

Steps:

1. Open `Billing > Invoices`.
2. Search by customer or use `Apply Filters` if needed.
3. Find the invoice with status `Pending Invoice Approval`.
4. Expand the invoice row to review charge lines.
5. Select the invoice checkbox.
6. Use the bottom action bar.
7. Click `Approve` to open the approval drawer.
8. Add approval reason if needed.
9. Click `Approve`.
10. Verify the invoice status changes to `Invoiced`.

Invoice detail columns visible after expanding:

| Column | What it means |
|---|---|
| Charge Name | Charge line included in the invoice. |
| Item Master | Item classification used on the invoice line. |
| Charge Amount | Amount from the approved charge. |
| Exchange Rate | Rate used if conversion applies. |
| Billing Amount | Final billing amount shown on the invoice line. |

Bottom action bar actions:

| Action | Use when |
|---|---|
| Approve | Invoice customer, period, lines, amount, and required fields are correct. |
| Reject | Invoice is wrong, incomplete, or should not be finalized. |
| Download Report | User needs invoice/report evidence. |
| Clear Selection | User selected the wrong invoice. |

Important behavior:

- Invoice approval can have one or more configured approval levels.
- Approval reason is optional in the shown UI, but local policy may still require a meaningful reason.
- `Pending Invoice Approval` means the invoice exists but is not final.
- `Invoiced` means the invoice is finalized. Corrections should normally use controlled adjustment flows such as rejection, waiver, credit note, or correction process rather than direct editing.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create an invoice from approved charges? | Create Invoice From Approved Charges - Select Charges |
| Why is Create Invoice disabled? | Create Invoice From Approved Charges - Select Charges |
| Where do I fill invoice fields? | Create Invoice From Approved Charges - Create Invoices Modal |
| Where do I approve the invoice? | Approve Invoice - Overview |
| What is the difference between Pending Invoice Approval and Invoiced? | Approve Invoice - Overview |

## Add Or Edit Invoice Waiver

Use this flow when an invoice has been created and a user needs to add or edit a waiver before final invoice approval. The example below uses a manual charge invoice, but the same waiver concept can apply to other invoice batches where waiver handling is enabled.

Navigation path:

```text
Billing > Invoices
```

Steps:

1. Open `Billing > Invoices`.
2. Find the invoice for the customer and billing period.
3. Expand the invoice row to review lines.
4. Use the row action menu.
5. Click `Edit waiver` if the invoice requires a waiver.
6. Fill waiver details and save.
7. Verify the invoice moves to `Pending Waiver Approval`.
8. Select the invoice row.
9. Click `Approve` from the bottom action bar.
10. In the `Approve Invoice` drawer, review the waiver approval message.
11. Add approval reason if needed.
12. Click `Approve`.
13. Verify final status becomes `Invoiced`.

Waiver fields visible in the `Edit waiver` modal:

| Field | Required | What it means | Example |
|---|---|---|---|
| Waiver Name | Yes | Name of the invoice-level reduction. | `Service Waiver` |
| Customer Name | System-filled | Customer on the invoice; normally read-only because it is inherited from the invoice batch. | `ACME Payments Group` |
| Item Master | Yes | Item classification for the waiver line. | `UPI Transaction Processing` |
| Year | System-filled | Billing year inherited from invoice context. | `2026` |
| Month | System-filled | Billing month inherited from invoice context. | `April` |
| Currency | System-filled | Waiver currency. | `INR` |
| Amount | Yes | Amount reduced from the invoice total. | `1500` |

Example:

```text
Manual charge invoice subtotal = INR 5,000
Waiver = INR 1,500
Final invoice amount after approved waiver = INR 3,500
```

Important behavior:

- Adding a waiver introduces a separate approval step; the invoice can show `Pending Waiver Approval`.
- The waiver appears as a separate line under the invoice details.
- The waiver amount is shown as a reduction, for example `(₹ 1,500)`.
- The invoice should not be treated as final until waiver approval and invoice finalization are complete.

## Create Credit Note - Overview

Use this flow when the user needs to issue a customer credit for a billing correction while preserving audit history.

Navigation path:

```text
Billing > Credit Notes
```

The Credit Notes page shows existing credit notes and has:

- Search box: `Search name, customers`
- Filter button: `Apply Filters`
- Top-right action: `+ Add a Credit Note`
- Table columns: Name, Customer, Item Master, Amount, Requested by & on, Status, Reason, Action
- Common status values include `Pending`, `Open`, and `Closed`

Important behavior:

- The amount is entered as a positive credit amount on the credit note form.
- After credit note creation approval, the platform creates a negative calculated charge in Billing Calculations.
- Credit note creation approval is separate from calculated-charge approval.
- The generated credit note calculated charge must be approved before it can continue into downstream billing and invoice handling.

Example demo credit note:

```text
Name: ACME April Transaction Fee Credit
Customer: ACME Payments Group
Item Master: UPI Transaction Processing
Issue Date: 01/05/2026
Credit Note Amount: INR 200
Reason: Duplicate transaction billing identified during April 2026 invoice review.
```

## Create Credit Note - Add Details

Steps:

1. Open `Billing > Credit Notes`.
2. Click `+ Add a Credit Note`.
3. Fill the `Add details` form.
4. Click `Save Credit Note`.
5. Verify the success toast and the new row on the Credit Notes page.

Fields visible in the `Add details` form:

| Field | Required | What it means | Example |
|---|---|---|---|
| Name | Yes | User-facing name for the credit note. Use a name that identifies the customer, billing period, and correction reason. | `ACME April Transaction Fee Credit` |
| Select Customer | Yes | Customer or hierarchy entity receiving the credit. | `ACME Payments Group` |
| Select Item master | Yes | Item master used to classify the correction. | `UPI Transaction Processing` |
| Issue Date | Yes | Date/month where the credit should apply. This controls the billing period where the generated credit note charge appears in Billing Calculations. | `01/05/2026` |
| Credit Note Amount | Yes | Positive credit amount entered by the user. The generated calculated charge is negative after approval. | `200` |
| Currency | Yes | Currency for the credit note. | `INR` |
| Reason | Yes | Business reason shown to approvers and retained for audit context. | `Duplicate transaction billing identified during April 2026 invoice review. Credit issued to reverse the excess UPI transaction processing fee billed to ACME Payments Group.` |
| Add description | Optional | Expands optional description input for extra supporting context. | Use when the reason needs more detail. |

After saving:

- A success message appears, for example `Credit note created successfully`.
- The row appears on the Credit Notes page with status `Pending`.
- The Credit Notes list shows the credit note amount as a positive amount, for example `₹200`.
- The row shows requester, request date, customer, item master, status, reason, and action menu.

## Create Credit Note - Approve Creation Request

Credit note creation goes through the common approval screen.

Navigation path:

```text
Billing > Approvals > Pending > Credit Notes
```

Steps:

1. Open `Billing > Approvals`.
2. Select the `Pending` tab.
3. Select the `Credit Notes` secondary tab.
4. Search for the credit note if needed.
5. Click `Review`.
6. Review the approval drawer.
7. Add a comment if needed.
8. Click `Approve` or `Reject`.

Approval screen details visible in the UI:

| UI element | What it means |
|---|---|
| Pending / History | Use Pending for active approval requests and History for completed requests. |
| Secondary tabs | Credit notes are separate from Customers, Charges, Plans, Item Master, and Hierarchy Config approvals. |
| Search credit note | Search field for finding the credit note approval request. |
| Review | Opens the approval drawer for the selected credit note. |
| Approval History | Shows maker-checker progress for the latest change. |
| Maker | User who initiated the credit note creation request. |
| Checker Approval | Current configured approval step. The number of checker levels depends on tenant approval configuration. |
| Basic information changed | Shows changed fields such as adjustment date, amount, currency, description, name, and reason. |
| Add comment | Optional for approval; required for rejection in the shown UI. |
| Attach files | Optional evidence upload. The shown UI allows up to 5 files, 5 MB each. |
| Reject | Rejects the credit note request. Use a clear reason. |
| Approve | Approves the credit note creation request. |

Important behavior:

- After creation approval succeeds, the Credit Notes approval table no longer shows that request under Pending.
- The credit note can then generate a calculated charge row in Billing Calculations.
- Approval levels are configurable; do not assume only one checker level.

## Create Credit Note - Approve Generated Calculated Charge

After the credit note creation request is approved, the generated billing impact appears in Billing Calculations as a credit note calculated charge.

Navigation path:

```text
Billing > Billing Calculations
```

Steps:

1. Open `Billing > Billing Calculations`.
2. Select the billing month that matches the credit note issue date, for example `May 2026`.
3. Use `Charge View` if you want to find the credit note row by charge name.
4. Open `All Charges`.
5. Search for the credit note name or customer if needed.
6. Find the row with the `Credit Note` tag.
7. Open the row action menu.
8. Use `Approve`, `Final Reject`, `Reprocess Reject`, `View Calculation`, or `View approval status` as appropriate.

Credit note row details visible in Billing Calculations:

| Column / value | What it means |
|---|---|
| Charge Name | Credit note name, for example `ACME April Transaction Fee Credit`. |
| Credit Note tag | Identifies the row as generated from a credit note, not a normal charge configuration. |
| Customer Name | Customer receiving the credit. |
| Item Master Name | Item master selected during credit note creation. |
| Created On | Date the calculated charge row was created. |
| Charge Amount | Negative amount, for example `-INR 200.00`. |
| Status | Starts as `Draft` before calculated-charge approval. |

Action menu options visible for the credit note calculated charge:

| Action | Use when |
|---|---|
| Approve | The credit note amount, customer, item master, and period are correct and should continue. |
| Final Reject | The credit note calculated charge should not proceed. |
| Reprocess Reject | The charge should be rejected for correction/reprocessing instead of final rejection. |
| View Calculation | User wants to inspect the credit note calculation details. For credit notes, the calculation is a negative adjustment based on the entered credit amount. |
| View approval status | User wants to see maker-checker progress for the calculated charge approval. |

The `Approve Charges` drawer shows:

| UI area | What to check |
|---|---|
| Selected charge summary | Charge name, customer name, and final amount. For the example, final amount is `-INR 200.00`. |
| Approval Progress | Maker and configured checker levels. |
| Approval Reason | Optional comment area for approval evidence. |
| Attach files | Optional supporting files, up to 5 files and 5 MB each in the shown UI. |
| Cancel / Approve | Cancel closes the drawer; Approve submits the approval decision. |

Important behavior:

- The credit note form amount and Credit Notes list amount are positive because the user enters a credit value.
- Billing Calculations shows the generated row as negative because it reduces billing.
- `View approval status` can show multiple checker levels, such as Checker 1, Checker 2, and Checker 3, depending on configuration.
- Once all required calculated-charge approvals are complete, the approval status drawer shows the charge status as `Approved`.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I create a credit note? | Create Credit Note - Add Details |
| Why is my credit note pending? | Create Credit Note - Approve Creation Request |
| Why does the credit note show as negative in Billing Calculations? | Create Credit Note - Approve Generated Calculated Charge |
| Where do I approve a credit note? | Create Credit Note - Approve Creation Request |
| Why does a credit note need another approval in Billing Calculations? | Create Credit Note - Approve Generated Calculated Charge |

## Invoice Rule Configuration - Overview

Use this flow when charges for the same customer should be grouped together for downstream billing and invoice preparation.

Navigation path:

```text
Settings > Invoice > Rule Configuration
```

The rule configuration screen has three working areas:

- `Customers` on the left
- `Charge configuration` on the top-right
- `Rules` on the bottom-right

The normal sequence is:

1. Select a customer or hierarchy branch from the left panel.
2. Review the available charge configurations for that branch.
3. Select one or more charges that should stay grouped together.
4. Click `Create Rule`.
5. Review the new rule card in the `Rules` section.
6. Click `Save Changes`.

Use invoice rules for grouping, not for calculation. They do not change how a charge amount is calculated.

## Invoice Rule Configuration - Choose Customer

Start by selecting the billing customer or hierarchy branch for which the rule should apply.

What the customer panel helps with:

- finding the target customer using search
- understanding how many eligible charges exist in that hierarchy
- limiting the charge list to the selected customer context

Example:

```text
Selected customer: ACME Payments Group
Charges in hierarchy: 4
```

Important behavior:

- Selecting a higher hierarchy node can expose charges created in that billing branch.
- Use the customer that represents the billing relationship you want to group operationally.
- If the expected charge is missing, first confirm it belongs to the selected customer branch and is not already grouped elsewhere.

## Invoice Rule Configuration - Select Charges To Group

After selecting a customer, review the charge table in the `Charge configuration` panel.

Columns shown in this panel include:

| Column | Meaning |
|---|---|
| Charge Name | Charge configuration name that can be mapped to a rule. |
| Customer Name | Customer tied to that charge. |
| Item | Item master associated with the charge. |
| Charge Type | Pricing type such as Composite, Flat/Volume Tiered, or Adhoc. |

How to use this section:

1. Search by charge name if needed.
2. Use customer filters if the screen provides them.
3. Select one or more charges using the checkboxes.
4. Click `Create Rule` after confirming the selected charges should move together.

Example grouped selection:

```text
Customer: ACME Payments Group
Selected Charges:
- ACME Composite Monthly fees
- ACME Progressive Transaction Fee
```

When to group charges together:

- they belong to the same billing customer
- they should move together in grouped billing review
- finance expects them to travel as one billing package

When not to group them together:

- they should appear as separate invoice packages
- one is a one-off recovery or exception charge that should stay isolated
- the charges belong to different commercial buckets even if they share a customer

Important behavior:

- A charge can be mapped to only one invoice rule at a time.
- Charges already mapped to another active rule should not appear as freely reusable choices.
- Charges left outside any rule remain ungrouped later in billing views.

## Invoice Rule Configuration - Create And Review Rules

After selecting charges, click `Create Rule`.

The created grouping appears in the `Rules` section as a rule card containing:

- rule name
- selected charges
- edit action
- `Ungroup` action

Example:

```text
Rule Name: ACME Monthly Core Billing
Included Charges:
- ACME Composite Monthly fees
- ACME Progressive Transaction Fee
```

What to check before saving:

- the selected charges belong together commercially
- no charge that should remain separate was included by mistake
- the rule name is understandable to billing and finance users

After confirming the rule card, click `Save Changes` in the top-right corner.

Good naming patterns:

- `ACME Monthly Core Billing`
- `ACME Platform And Transaction Fees`
- `ACME One-Time Adjustments`

Avoid vague names such as:

- `Rule 1`
- `Billing Rule`
- `New Rule`

## Invoice Rule Configuration - Ungroup Or Correct A Rule

Use `Ungroup` when the wrong charges were combined or when a charge should be reassigned.

Use `Edit` when the grouping is conceptually right but the selected set or rule name needs adjustment.

Operational guidance:

- Ungroup before downstream billing activity has heavily relied on the rule, if possible.
- If grouped charges have already progressed through billing workflow, removing the rule can be blocked or require cleanup.
- If a user says a charge is approved but not appearing in the expected grouped package, check whether it is mapped to the correct invoice rule or still ungrouped.

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| How do I group charges for invoicing? | Invoice Rule Configuration - Overview |
| Why is a charge not showing under the grouped billing bucket I expected? | Invoice Rule Configuration - Select Charges To Group |
| Can I put composite and tiered charges in the same rule? | Invoice Rule Configuration - Select Charges To Group |
| Why can I not reuse the same charge in another rule? | Invoice Rule Configuration - Select Charges To Group |
| What does Ungroup do? | Invoice Rule Configuration - Ungroup Or Correct A Rule |

## Invoice Field Configuration - Overview

Use this flow to define the invoice form fields that users must fill while creating invoice batches.

Navigation path:

```text
Settings > Invoice > Field Configuration
```

This screen controls invoice metadata fields such as finance dates, references, notes, or customer-specific invoice inputs.

The page can include:

- `Configuration`
- `Pending Request`
- `History & Audits`

The main configuration table is organized by:

| Column | Meaning |
|---|---|
| Section | Business grouping for fields. |
| Field Name | User-facing label. |
| Input Type | Allowed input type. |
| Status | Whether the field is active. |
| Required | Whether invoice creation can proceed without that field. |
| Default value | Optional starting value. |
| Action | Edit or management action for the field. |

## Invoice Field Configuration - Add A Field

Click `Add a field` to open the field form.

Fields used in the form:

| Field | Required | What it means | Example |
|---|---|---|---|
| Set Section | Yes | Section under which the field should appear on the invoice form. | `Finance Dates` |
| Field label | Yes | User-facing field name shown during invoice creation. | `Due Date` |
| Input type | Yes | Allowed value type. | `Date` |
| Default value | Optional | Starting value shown to the user if configured. | blank |
| Required | Optional toggle | Makes the field mandatory for invoice creation. | enabled |

Recommended examples:

```text
Section: Finance Dates
Field label: Posting Date
Input type: Date
Default value: blank
Required: enabled

Section: Reference Details
Field label: PO Number
Input type: Text
Default value: blank
Required: disabled
```

Good practices:

- Put related fields into the same section.
- Keep labels business-friendly.
- Use `Required` only when invoice creation should truly stop without the value.
- Prefer short, unambiguous labels over internal names.

## Invoice Field Configuration - Save And Downstream Effect

After adding or editing fields, use `Save Configuration`.

Downstream effect:

- the configured fields appear during invoice creation
- required fields must be completed before invoice batch creation can succeed
- changes should be reviewed carefully because billing users rely on these labels and sections while creating invoices

Common user questions this section answers:

| User question | Relevant section |
|---|---|
| Where do I configure invoice form fields? | Invoice Field Configuration - Overview |
| How do I add PO Number or Due Date to invoice creation? | Invoice Field Configuration - Add A Field |
| Why is invoice creation asking for extra fields? | Invoice Field Configuration - Save And Downstream Effect |
| What does Required do in invoice field configuration? | Invoice Field Configuration - Add A Field |
