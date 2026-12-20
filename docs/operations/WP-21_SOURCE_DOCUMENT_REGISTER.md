# WP-21 — Source Document Register (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)

| Balance Category | Expected Source Document | Staging / Repo Status | Required Action Before Posting |
|---|---|---|---|
| Bank & Cash (`1010`, `1020`, `1030`) | Bank statement(s) as of `2026-12-31` & cash count | **Missing** (`finance_bank_accounts = 0`) | Configure bank account in NEXUS & attach statement |
| Customer AR (`1100`) | Customer-level open invoice aging as of `2026-12-31` | **Missing** (7 `DRAFT`, 3 `VOIDED` synthetic invoices only) | Supply open AR list or confirm `0.00` |
| Supplier AP (`2010`) | Supplier-level open bill aging as of `2026-12-31` | **Missing** (5 `DRAFT` synthetic bills only) | Supply open AP list or confirm `0.00` |
| Customer Advances (`2150`) | Unapplied customer deposit schedule | **Missing** (`ADV-2027-0001` is `VOIDED`) | Supply open advances or confirm `0.00` |
| Vendor Prepayments (`1310`) | Unapplied vendor prepayment schedule | **Missing** (`VPP-2027-0001` is `VOIDED`) | Supply open prepayments or confirm `0.00` |
| Inventory (`1210`) | SKU-level physical count & cost valuation | **Missing** (`finance_inventory_movements = 0`) | Supply valuation or confirm `0.00` |
| Fixed Assets (`1500`, `1700`) | Fixed asset register (cost & accum. depr.) | **Missing** (`finance_fixed_assets = 0`) | Supply asset schedule or confirm `0.00` |
| Tax (`2210`, `2220`) | UAE VAT filing / TRN & tax policy config | **Missing** (`finance_tax_policies = 0`) | Configure UAE 5% VAT policy & supply balance |
| Loans & Equity (`2500`, `3010`, `3200`) | Loan statement, capital & retained earnings TB | **Missing** | Supply signed prior-period Trial Balance |
