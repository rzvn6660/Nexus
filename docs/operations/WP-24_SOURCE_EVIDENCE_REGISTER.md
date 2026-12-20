# WP-24 — Source Evidence Register (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)

**As-At Date:** `2026-12-31` | **Base Currency:** `AED` | **Checked Paths:** `data/uploads/`, `data/tenants/68cda3df-76e8-4f09-b7d2-d35a71543b1b/`, `nexus_staging_db`

| # | Evidence Category | Source Filename | Document Date | Currency | Reporting Period | Verification Status | Notes |
|---|---|---|---|---|---|---|---|
| 1 | Signed Trial Balance | *None supplied* | `2026-12-31` | `AED` | FY2026 Close | **MISSING** | Required before any OB batch |
| 2 | Bank Statements & Reconciliations | *None supplied* | `2026-12-31` | `AED` | Dec 2026 | **MISSING** | `finance_bank_accounts = 0` |
| 3 | Customer AR Aging Schedule | *None supplied* | `2026-12-31` | `AED` | Dec 2026 | **MISSING** | Staging has only 7 `DRAFT` / 3 `VOIDED` synthetic invoices |
| 4 | Supplier AP Aging Schedule | *None supplied* | `2026-12-31` | `AED` | Dec 2026 | **MISSING** | Staging has only 5 `DRAFT` synthetic bills |
| 5 | Customer Advances Schedule (`2150`) | *None supplied* | `2026-12-31` | `AED` | Dec 2026 | **MISSING** | `ADV-2027-0001` is `VOIDED` |
| 6 | Vendor Prepayments Schedule (`1310`) | *None supplied* | `2026-12-31` | `AED` | Dec 2026 | **MISSING** | `VPP-2027-0001` is `VOIDED` |
| 7 | Inventory Valuation | *None supplied* | `2026-12-31` | `AED` | Dec 2026 | **MISSING** | `finance_inventory_movements = 0` |
| 8 | Fixed Asset Register & Depr. | *None supplied* | `2026-12-31` | `AED` | Dec 2026 | **MISSING** | `finance_fixed_assets = 0` |
| 9 | UAE VAT Return & TRN / Tax Config | *None supplied* | `2026-12-31` | `AED` | Dec 2026 | **MISSING** | `finance_tax_policies = 0` |
| 10 | Loans, Equity & Retained Earnings | *None supplied* | `2026-12-31` | `AED` | FY2026 Close | **MISSING** | Required to balance TB |
