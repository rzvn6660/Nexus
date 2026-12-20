# WP-21 — Proposed Opening Balance Schedule (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)

**Cutover / Balance Date:** `2027-01-01` | **Currency:** `AED` | **Batch Status:** `UNRESOLVED — DO NOT POST`

| Code | Account Name | Normal Balance | Proposed Dr (AED) | Proposed Cr (AED) | Supporting Source Document | Source Date | Reconciliation Status | Maker / Checker Status | Variance / Notes |
|---|---|---|---|---|---|---|---|---|---|
| `1020` | Operating Bank Account | DEBIT | `UNRESOLVED` | `0.00` | Signed bank statement as of `2026-12-31` | Missing | `UNRESOLVED` | Pending Maker & Checker | `finance_bank_accounts = 0` |
| `1030` | Petty Cash | DEBIT | `UNRESOLVED` | `0.00` | Signed petty cash count sheet | Missing | `UNRESOLVED` | Pending Maker & Checker | Confirm if `0.00` |
| `1100` | Trade Accounts Receivable (Debtors) | DEBIT | `UNRESOLVED` | `0.00` | Open customer AR aging schedule | Missing | `UNRESOLVED` | Pending Maker & Checker | Pilot has only 7 `DRAFT` / 3 `VOIDED` synthetic invoices |
| `1210` | Merchandise Inventory Asset | DEBIT | `UNRESOLVED` | `0.00` | Physical stock valuation sheet | Missing | `UNRESOLVED` | Pending Maker & Checker | `finance_inventory_movements = 0` |
| `1310` | Vendor Prepayments / Advances | DEBIT | `UNRESOLVED` | `0.00` | Unapplied vendor prepayment schedule | Missing | `UNRESOLVED` | Pending Maker & Checker | `VPP-2027-0001` is `VOIDED` |
| `1500` | Store Fixtures and Equipment | DEBIT | `UNRESOLVED` | `0.00` | Fixed asset register (cost) | Missing | `UNRESOLVED` | Pending Maker & Checker | `finance_fixed_assets = 0` |
| `1700` | Accumulated Depreciation - Equipment | CREDIT | `0.00` | `UNRESOLVED` | Fixed asset register (accum. depr.) | Missing | `UNRESOLVED` | Pending Maker & Checker | `finance_fixed_assets = 0` |
| `2010` | Trade Accounts Payable (Creditors) | CREDIT | `0.00` | `UNRESOLVED` | Open supplier AP aging schedule | Missing | `UNRESOLVED` | Pending Maker & Checker | Pilot has only 5 `DRAFT` synthetic bills |
| `2150` | Customer Advances / Deposits | CREDIT | `0.00` | `UNRESOLVED` | Unapplied customer advance schedule | Missing | `UNRESOLVED` | Pending Maker & Checker | `ADV-2027-0001` is `VOIDED` |
| `2210` | Sales Tax / VAT Output Payable | CREDIT | `0.00` | `UNRESOLVED` | UAE FTA VAT return / payable schedule | Missing | `UNRESOLVED` | Pending Maker & Checker | `finance_tax_policies = 0` |
| `2220` | Sales Tax / VAT Input Recoverable | DEBIT | `UNRESOLVED` | `0.00` | UAE FTA VAT return / recoverable schedule | Missing | `UNRESOLVED` | Pending Maker & Checker | `finance_tax_policies = 0` |
| `2500` | Bank Borrowings and Credit Facility | CREDIT | `0.00` | `UNRESOLVED` | Loan / facility statement | Missing | `UNRESOLVED` | Pending Maker & Checker | Confirm if `0.00` |
| `3010` | Owner Capital / Contributed Capital | CREDIT | `0.00` | `UNRESOLVED` | Trade license / MOA / capital schedule | Missing | `UNRESOLVED` | Pending Maker & Checker | Balancing equity component |
| `3200` | Retained Earnings (Historical) | CREDIT | `0.00` | `UNRESOLVED` | Signed prior-year Trial Balance | Missing | `UNRESOLVED` | Pending Maker & Checker | Balancing equity component |

**Proposed Batch Totals:** `Total Debits = UNRESOLVED` | `Total Credits = UNRESOLVED` | `Variance = N/A (Zero balances posted)`
