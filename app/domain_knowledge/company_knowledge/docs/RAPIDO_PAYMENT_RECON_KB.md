# Rapido Payment Reconciliation — Knowledge Base

**Company:** ROPPEN TRANSPORTATION SERVICES PRIVATE LIMITED (Rapido)
**Domain:** Payment Operations / Financial Reconciliation
**Data Period:** March 2025 (primary window: 03-03-2025 to 09-03-2025)

---

## Business Overview

Rapido is an Indian mobility platform offering bike taxi, auto, and cab rides. This knowledge base covers Rapido's payment reconciliation system, which verifies that every payment processed by an external Payment Gateway (PG) is correctly reflected in Rapido's internal Order Management System (OMS), and that every settlement received from a PG matches what was recorded in PG transaction logs.

Reconciliation is run weekly on AWS Athena. The standard transaction window is 7 days (e.g., 03-03-2025 to 09-03-2025), and the corresponding settlement window is T+1 to T+3 business days later (e.g., 04-03-2025 to 12-03-2025).

---

## Product Channels

Rapido has two distinct payment channels, each with its own OMS ledger and PG feeds.

**QR Code (QR) channel** is used when a customer pays a driver at the end of a ride by scanning a QR code. These transactions are debits from the customer side. The OMS wallet name for QR is `qrcode`. Transaction subtypes are `order` (most common), `qrcodePayment`, and `tip`.

**Captain Wallet channel** is used when a driver (called a captain) recharges their Rapido wallet, which they need to accept ride bookings. These are credit transactions to the captain's wallet. The subtype is always `walletRecharge` and the owner type is always `captain`.

---

## Payment Gateways

Rapido uses four payment gateways. Razorpay and Paytm handle both channels. Cashfree and Nutana handle only the Captain Wallet channel.

**Razorpay** processes payments via UPI (99%+ of volume) with a small fraction of card payments in the wallet channel. Razorpay payment IDs follow the format `pay_XXXXXXXXXX` (e.g., `pay_Q1As5uH4UWtw8y`). Settlement batches are identified by `setl_XXXXXXXXXXXX` (e.g., `setl_Q2FGyRM0Uq61IT`). Raw transaction statuses are `captured`, `failed`, and `refunded`.

**Paytm** processes payments via UPI and Net Banking. The merchant ID for the QR channel is `Rapido82226965467040` and for the Wallet channel is `Rapido82042789054988`. Paytm uses product code `DYNAMIC_QR` for the QR channel and `NATIVE` for the Wallet channel. Raw statuses are `SUCCESS`, `FAILED`, and `REFUNDED`. An important data quirk: all Paytm string fields in the CSV are wrapped in single quotes (e.g., `'SUCCESS'`), so Athena queries must use `TRIM(BOTH '''' FROM column)` to clean them before any comparison or cast.

**Cashfree** processes captain wallet recharges. Transaction statuses include `success`, `failed`, `cancelled`, `user_dropped`, and `incomplete`. The settlement file for Cashfree is a batch-level summary (not individual transactions), with one row per daily batch. Settlement type is always `STANDARD`.

**Nutana** processes captain wallet recharges. Transaction status is `captured` for success, `failed`, or `refunded`. In the settlement table, the entity type field uses `payment` (for successful payments) and `refund`. Nutana IDs must be cast to VARCHAR before joining because the transaction `csv_id` and settlement `entity_id` can be different types.

---

## Status Normalization

Before any reconciliation comparison, all PG-specific statuses are normalized to a common three-value schema. This normalization is applied in every Athena query.

**PAYRN** (payment received / successful):
- Razorpay: `captured`
- Paytm: `success`
- Cashfree: `success`
- Nutana: `captured`
- OMS: `complete`, `success`

**FAILED**:
- Razorpay: `failed`
- Paytm: `failed`
- Cashfree: `failed`, `cancelled`, `user_dropped`, `incomplete`
- Nutana: `failed`
- OMS: `failed`

**REFUND**:
- Razorpay: `refunded`
- Paytm: `refunded`
- Cashfree: `refund`
- Nutana: `refunded`
- OMS: `refunded`

**UNKNOWN** is assigned to any status that does not match the above. Only `PAYRN` and `REFUND` transactions are included in reconciliation output; `FAILED` and `UNKNOWN` are excluded via a `WHERE` filter.

---

## Reconciliation Type 1 — PG Transaction vs PG Settlement

This reconciliation compares what a payment gateway recorded as processed against what it actually settled. It is run separately for each gateway.

The logic uses a FULL OUTER JOIN between the transaction table (System A) and the settlement table (System B) on the order/entity ID. Two conditions must both be true for a match: the normalized status must be the same in both tables, and the amounts must be equal when rounded to 2 decimal places.

**Reconciliation remarks produced:**
- `{PG} - Matched` — status and amount match between the transaction and settlement record.
- `{PG} - Mismatch` — at least one of status or amount does not match.
- `{PG} - Not Found in PG Txn` — a settlement record exists but there is no corresponding transaction record.
- `{PG} - Not Found in Settlement` — a transaction record exists but there is no corresponding settlement record.
- `{PG} - Unknown` — edge cases not covered by the above.

**Join keys and date formats per gateway:**
- Razorpay: `csv_id` (transactions) joins `entity_id` (settlements). Date format: `%d/%m/%Y %H:%i:%s` on both sides.
- Paytm: `order_id` (trimmed) on both sides. Transaction date uses TIMESTAMP cast; settlement date uses `%d-%m-%Y`.
- Cashfree: `order_id` on both sides. Date format: `%Y-%m-%d %H:%i:%s` on both sides.
- Nutana: `csv_id` (transactions) joins `entity_id` (settlements), both cast to VARCHAR. Date format: `%d/%m/%Y %H:%i:%s` on both sides.

---

## Reconciliation Type 2 — OMS vs PG (Cross-system)

This reconciliation compares Rapido's internal OMS wallet ledger against all four payment gateway transaction feeds simultaneously. It surfaces cases where the OMS recorded a transaction that no PG can confirm, or where a PG transaction has no corresponding OMS record.

The OMS table is `captain_wallet_oms`. The OMS `order_id` for wallet transactions follows the format `{pg_payment_id}-{captain_id}`, for example `pay_Q3LgDLXynUqUDS-66674c93f883d57130501417`. To join against PG data, the PG payment ID is extracted using `split_part(order_id, '-', 1)`, which returns `pay_Q3LgDLXynUqUDS`.

The query does FULL OUTER JOINs from the OMS to all four PG datasets. The `PG/OMS` label identifies which gateway handled the transaction, checked in priority order: Paytm → Cashfree → Razorpay → Nutana → OMS only.

The `eligible_for_settlement` flag is set to `Yes` if at least one PG shows a `PAYRN` status, and `No` if all PGs show `FAILED`/`UNKNOWN` or no PG match is found.

**recon_status_new values:**
- `matched` — OMS and PG agree on both status and amount.
- `not found` — one side is entirely missing.
- `Not matched` — both sides present but disagree.

**remark2 values (granular breakdown):**
- `matched value and status` — full match.
- `not matched value` — status agrees but amounts differ.
- `not matched status` — amounts agree but statuses differ.
- `not matched value + status` — both amount and status differ.
- `not found in sys b` — OMS record has no matching PG transaction.
- `not found in sys a` — PG transaction has no matching OMS record.
- `unclassified` — edge case not covered above.

---

## Athena Tables

**`captain_wallet_oms`** is Rapido's internal OMS ledger for captain wallet transactions. Key columns: `order_id`, `walletamount`, `status`, `transaction_createddate` (format: `%d-%m-%Y`), `owner_type`. The `order_id` encodes both the PG payment reference and the captain ID joined by a hyphen.

**`razorpay_payments`** holds Razorpay transaction data. Key columns: `csv_id` (payment ID), `amount`, `status`, `csv_created_at` (format: `%d/%m/%Y %H:%i:%s`).

**`razorpay_captain_wallet_recon`** holds Razorpay settlement data. Key columns: `entity_id`, `amount`, `transaction_entity`, `settled_at` (format: `%d/%m/%Y %H:%i:%s`).

**`rapido_cashfree_captain_wallet_transaction`** holds Cashfree transaction data. Key columns: `order_id`, `amount`, `transaction_status`, `transaction_time` (format: `%Y-%m-%d %H:%i:%s`).

**`cashfree_captain_wallet`** holds Cashfree settlement data. Key columns: `order_id`, `amount`, `transaction_status`, `settled_on` (format: `%Y-%m-%d %H:%i:%s`).

**`nutana_payments`** holds Nutana transaction data. Key columns: `csv_id`, `id`, `amount`, `status`, `csv_created_at` (format: `%d/%m/%Y %H:%i:%s`), `error_code`, `error_description`.

**`nutana_settlement_recon`** holds Nutana settlement data. Key columns: `entity_id`, `amount`, `transaction_entity`, `settled_at` (format: `%d/%m/%Y %H:%i:%s`).

**`paytm_transactions`** holds Paytm transaction data. Key columns: `order_id`, `transaction_id`, `amount`, `status`, `transaction_date` (requires TIMESTAMP cast). All string values are single-quote wrapped.

**`paytm_captain_wallet_settlement`** holds Paytm settlement data. Key columns: `order_id`, `amount`, `status`, `settled_date` (format: `%d-%m-%Y`). All string values are single-quote wrapped.

---

## Data File Inventory

The raw data files are organized into two folders under `new_rapido_upload/`: one for QR channel and one for Wallet channel.

**QR channel files:**
- `rapido_metabase_qr_oms.csv` — approximately 1,048,575 rows, 93 MB. Contains QR OMS transaction exports from Metabase for the period 03-03-2025 to 09-03-2025. All records are `success` status and `debit` type.
- `rapido_razorpay_settlement_qr.csv` — approximately 252,218 rows, 93 MB. Contains Razorpay settlement records for QR payments. All are UPI, all are `payment` entity type.
- `rapido_paytm_settlement_qr.csv` — approximately 2 GB. Contains Paytm settlement records for QR payments. Product code is `DYNAMIC_QR`.

**Wallet channel files:**
- `rapido_metabase_wallet_oms.csv` — approximately 432,126 rows, 56 MB. Contains Captain Wallet OMS recharge records from Metabase for 03-03-2025 to 09-03-2025. All records are `success`, `credit`, `captain`, `walletRecharge`.
- `rapido_razorpay_settlement_wallet.csv` — approximately 185,100 rows, 82 MB. Contains Razorpay settlement for wallet recharges. Mostly UPI with ~227 card transactions.
- `rapido_paytm_settlement_wallet.csv` — approximately 1.2 GB. Contains Paytm settlement for wallet recharges. Product code is `NATIVE`. The `udf2` field contains `captain_recharge` and `udf3` contains the internal recharge request UUID.
- `rapido_cashfree_settlement_wallet.csv` — 8 rows. Cashfree batch-level settlement summary, one row per daily batch. Total net settlement across 8 batches for March 2025 is approximately ₹1.34 crore.

---

## OMS CSV Schema — QR Channel

File: `rapido_metabase_qr_oms.csv`

- **orderid** — 24-character lowercase hex string, MongoDB-style document ID (e.g., `67cc6ddd4e3fc53d8ccc7a0e`). This is the primary identifier for QR transactions.
- **Amount** — float, transaction amount in INR.
- **walletName** — always `qrcode` in this file.
- **transaction_status** — always `success` in this dataset.
- **transaction_type** — always `debit` (customer paying for a ride).
- **Transaction_createdDate** — date string in `DD-MM-YYYY` format.
- **subtype** — one of `order` (96.3%), `qrcodePayment` (2.6%), or `tip` (1.1%).
- **RapidoUserID** — 24-character hex, the Rapido customer/user ID.

---

## OMS CSV Schema — Captain Wallet Channel

File: `rapido_metabase_wallet_oms.csv`

- **order_id** — string in format `{pg_payment_id}-{captain_id}` (e.g., `pay_Q3LgDLXynUqUDS-66674c93f883d57130501417`). The part before the first hyphen is used as the PG join key.
- **walletAmount** — float, recharge amount in INR.
- **Status** — always `success` in this dataset.
- **transaction_type** — always `credit` (captain receiving funds).
- **owner_type** — always `captain`.
- **Transaction_createdDate** — date string in `DD-MM-YYYY` format.
- **Rapido_customerID** — 24-character hex, the captain's Rapido ID.
- **SettledBy** — always `rapido`.
- **subtype** — always `walletRecharge`.

---

## Settlement CSV Schema — Razorpay (QR and Wallet)

Files: `rapido_razorpay_settlement_qr.csv` and `rapido_razorpay_settlement_wallet.csv` share the same schema.

- **transaction_entity** — `payment` or `refund`.
- **entity_id** — Razorpay payment ID in format `pay_XXXXXXXXXX`. This is the primary join key to OMS and PG transaction tables.
- **amount** — float, transaction amount in INR.
- **currency** — always `INR`.
- **fee (exclusive tax)** — float, MDR fee charged by Razorpay.
- **tax** — float, GST on the MDR fee.
- **debit** — amount debited from merchant.
- **credit** — amount credited to merchant.
- **payment_method** — `upi` (dominant) or `card`.
- **entity_created_at** — datetime in format `DD/MM/YYYY HH:MM:SS`.
- **payment_captured_at** — datetime in format `DD/MM/YYYY HH:MM:SS`.
- **payment_notes** — JSON string containing metadata: `channel` (`upiOrderPayment` for QR, `captain_recharge` for wallet), `requestId`, `correlationId`, `rapidoUserId`, `rapidoCity`, `rapidoAppVersion`, `qrCodeVersion`.
- **entity_description** — `QRv2 Payment` for QR channel; `Recharge wallet` for wallet channel.
- **settlement_id** — Razorpay settlement batch ID in format `setl_XXXXXXXXXXXX`.
- **settled_at** — datetime in format `DD/MM/YYYY HH:MM:SS`.
- **settlement_utr** — bank UTR in format `UTIBR7YYYYMMDDXXXXXXXX`.
- **settled_by** — always `Razorpay`.
- **additional_utr** — secondary UTR, usually same as `settlement_utr`.

---

## Settlement CSV Schema — Paytm (QR and Wallet)

Files: `rapido_paytm_settlement_qr.csv` and `rapido_paytm_settlement_wallet.csv` share the same schema with 92 columns. All string values are wrapped in single quotes.

- **transaction_id** — quoted 35-digit numeric string, Paytm's internal transaction ID.
- **order_id** — quoted 20-character hex, merchant order ID. This is the primary join key.
- **transaction_date** — quoted datetime string in `DD-MM-YYYY HH:MM:SS` format.
- **transaction_type** — always `ACQUIRING`.
- **status** — `SUCCESS`, `FAILED`, or `REFUNDED`.
- **original_mid** — merchant ID (`Rapido82226965467040` for QR, `Rapido82042789054988` for wallet).
- **merchant_name** — `ROPPEN TRANSPORTATION SERVICES PRIVATE LIMITED`.
- **customer_id** — Rapido user/captain ID (hex).
- **amount** — quoted float, transaction amount in INR.
- **commission** — MDR commission (usually `0.0`).
- **gst** — GST on MDR (usually `0.0`).
- **utr_no** — bank UTR for the settlement batch.
- **payout_date** — date in `DD-MM-YYYY` format.
- **settled_date** — settlement date in `DD-MM-YYYY` format.
- **payment_mode** — `UPI` or `NET_BANKING`.
- **settled_amount** — net amount after fees.
- **product_code** — `DYNAMIC_QR` (QR channel) or `NATIVE` (wallet channel).
- **gateway** — Paytm gateway code (e.g., `PTYIC1IN`).
- **settlement_type** — always `online_settlement`.
- **pos_id** — Rapido captain/user ID.
- **udf2** — transaction purpose: `upiOrderPayment` (QR) or `captain_recharge` (wallet).
- **udf3** — internal request reference UUID.
- **partner_id** — captain/partner Rapido ID.

---

## Settlement CSV Schema — Cashfree (Wallet only)

File: `rapido_cashfree_settlement_wallet.csv` — this is a batch-level summary with 8 rows, not individual transactions.

- **Id** — integer, Cashfree's batch settlement ID.
- **Total Transaction Amount** — gross transaction amount for the entire batch in INR.
- **Settlement Amount** — amount after Cashfree deductions.
- **Adjustment** — any adjustments applied (usually 0).
- **Net Settlement Amount** — final amount credited to Rapido's bank account.
- **From** — batch start datetime.
- **Till** — batch end datetime.
- **Status** — always `Processed`.
- **UTR No.** — bank UTR reference for this batch transfer.
- **Settlement Date** — datetime when the amount was credited to Rapido's bank.
- **Settlement Type** — always `STANDARD`.
- **Settlement Charge** — Cashfree platform charge (usually 0).
- **Settlement Tax** — tax on charge (usually 0).
- **Remarks** — usually `N/A`.

The 8 settlement batches cover 03-03-2025 to 12-03-2025, with individual daily batches ranging from approximately ₹12 lakh to ₹37 lakh. The weekend batch (07-09 March) is grouped into one entry. Total net settlement across all 8 batches is approximately ₹1.34 crore.

---

## ID and Reference Formats

**QR OMS Order ID** — 24-character lowercase hex string (e.g., `67cc6ddd4e3fc53d8ccc7a0e`). This is a MongoDB-style document ID used as the primary key for QR transactions.

**Wallet OMS Order ID** — format `{pg_payment_id}-{captain_id}` (e.g., `pay_Q3LgDLXynUqUDS-66674c93f883d57130501417`). The PG payment ID before the hyphen is extracted via `split_part(order_id, '-', 1)` for joining to PG tables.

**Razorpay Payment ID** — format `pay_XXXXXXXXXX` (e.g., `pay_Q1As5uH4UWtw8y`). Alphanumeric, 14 characters after the prefix.

**Razorpay Settlement Batch ID** — format `setl_XXXXXXXXXXXX` (e.g., `setl_Q2FGyRM0Uq61IT`).

**Paytm Transaction ID** — 35-digit numeric string stored with surrounding single quotes in CSV (e.g., `'20250310210360000105962609272548178'`).

**Paytm Order ID** — 20-character hex string stored with surrounding single quotes (e.g., `'0f884981aa005c67981e'`).

**Cashfree Settlement Batch ID** — integer (e.g., `133988668`).

**Rapido User / Captain ID** — 24-character lowercase hex string (e.g., `6682ad19cf378fb4b134f79a`). Shared across all systems as the person identifier.

**Bank UTR** — format `UTIBR7YYYYMMDDXXXXXXXX` (e.g., `UTIBR72025030300003935`). Used across Razorpay, Paytm, and Cashfree to trace bank transfers. UTI Bank issues these references.

---

## Settlement Timing and Flow

Rapido's settlement cycle follows a T+1 to T+3 pattern. A transaction occurring on day T is typically initiated for settlement on T+1, processed on T+2, and credited to Rapido's bank account on T+3. The Athena reconciliation queries account for this lag by using a wider date range for the settlement window than for the transaction window.

For the March 2025 recon cycle, transactions from 03-03-2025 to 09-03-2025 are matched against settlements dated 04-03-2025 to 12-03-2025. Razorpay and Cashfree sometimes group multiple days into a single settlement batch (for example, the Cashfree batch covering 07-03-2025 through 09-03-2025 was settled together on 10-03-2025). Paytm settles daily with a T+1 lag.

---

## Data Quality Issues

**Paytm single-quote wrapping** — Every string field in Paytm CSV files is stored with surrounding single quotes. All Athena queries for Paytm data must use `TRIM(BOTH '''' FROM column)` before any comparison or type cast. Failing to trim will cause all joins to fail silently.

**Wallet OMS order_id structure** — The captain wallet OMS order_id is a composite key. Joining it directly to PG tables will fail. Always use `split_part(order_id, '-', 1)` to extract just the PG payment ID for joins.

**Nutana ID type mismatch** — The `csv_id` in `nutana_payments` and `entity_id` in `nutana_settlement_recon` may be stored as different types. Always cast both to VARCHAR before joining.

**Cashfree settlement is batch-level only** — The Cashfree settlement file (`rapido_cashfree_settlement_wallet.csv`) contains only 8 rows representing daily batches. It cannot be used for transaction-level reconciliation. Transaction-level Cashfree recon must use the Athena tables `rapido_cashfree_captain_wallet_transaction` and `cashfree_captain_wallet`.

**Paytm amount fields require CAST** — The `amount` field in Paytm tables is stored as a string (with surrounding quotes). Always `TRIM` first, then `CAST AS DOUBLE` before arithmetic operations.

**Metabase export error row** — The wallet OMS file contains one row with a Metabase server error (HTTP 503) instead of transaction data. This row must be filtered out during processing.

**Large file sizes** — The Paytm QR settlement file is approximately 2 GB and the Paytm wallet settlement file is approximately 1.2 GB. These cannot be opened in standard spreadsheet tools. Processing should be done via Athena, PySpark, or chunked pandas reads.
