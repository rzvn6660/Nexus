# NEXUS WP-5D — Staging Business Acceptance Report

**Date:** 2026-12-15  
**Environment:** `nexus-staging` only (`http://127.0.0.1:8001`, `http://127.0.0.1:3001`)  
**Deployed Commit:** `c04b04d` (`042_commercial_and_purchasing_workflows` on `nexus_staging_db`)  
**Verdict:** **PASS**

---

## 1. Executive Summary & Test Counts

| Suite | Passed | Failed | Scope |
| :--- | :---: | :---: | :--- |
| **WP-5D API & Accounting Acceptance (`wp5d_api_acceptance.py`)** | **13** | **0** | Synthetic tenant setup, COA, Master Data CRUD, Quotation->SO->Invoice, PO->Partial/Full GRN->Bill->3-Way Match, Payment Queues & Partial Allocations, GL Statements, Tenant Isolation, Maker/Checker |
| **WP-5D Playwright UI Acceptance (`wp5d_ui_acceptance.py`)** | **5** | **0** | Login, Master Data, Commercial & 3-Way Match, Receivables/Payables Queues, GL Statements (IS/BS/CF/TB), 0 console errors, 0 HTTP 5xx |
| **Existing WP-4x E2E Regression (`backend/tests/e2e/test_wp4*.py`)** | **2** | **2** | `test_wp4c` & `test_wp4e` passed; `test_wp4a` & `test_wp4d` failed due to stale test-script assumptions (details below) |
| **Total** | **20** | **2** | All core staging business, accounting, security, and UI workflows passed |

---

## 2. Synthetic Staging Business & Isolation

- **Primary Synthetic Organization (`org_a`):** `c0cf3d1d-58fe-4ef3-82a4-292cc1d13cf1` (`WP5D OrgA ba17b5d3`)
- **Primary Synthetic Business (`biz_a`):** `69b16b77-dd5d-4965-a211-4d0b42376b05` (`WP5D Synthetic Biz ba17b5d3`)
- **Maker User:** `wp5d_maker_ba17b5d3@nexus.test` (`owner` on `org_a`)
- **Checker User:** `wp5d_checker_ba17b5d3@nexus.test` (`admin` on `org_a` for dual-control verification)
- **Tenant Isolation Probe User:** `wp5d_tenantc_ba17b5d3@nexus.test` (separate org/business)
- **Cleanup Policy:** Posted GL journals and chained `FinancialAuditEvent` records are immutable by design; synthetic records remain isolated in `WP5D*` tenants without modifying any existing demo or real business data.

---

## 3. Workflow & Security Acceptance Results (API)

1. **Master Data CRUD (`13/13` run `ba17b5d3`):** Created Customer (`id=5609`, `C5D-ba17`), Product (`id=872`, `SKU5D-ba17`, price `150.00`, cost `80.00`), and Supplier (`id=e45a669c-813d-411d-a7ab-4123901f7b86`, `S5D-ba17`).
2. **Quotation -> Sales Order:** Created `QT-5D-ba17` (10 × 150.00 + 5% tax = `1575.00`), Checker approved, Maker accepted, converted to `SO-5D-ba17` (`DRAFT`, `1575.00`). Confirmed `0` GL journals posted.
3. **Sales Order -> Draft Invoice -> Issue:** Checker approved `SO-5D-ba17`, converted to draft invoice `INV-5D-ba17` (still `0` GL journals), Checker issued invoice (`1` GL journal posted; duplicate issue rejected with HTTP `400`).
4. **Purchase Order -> Partial & Full GRN:** Created `PO-5D-ba17` (10 × 80.00 + 5% tax = `840.00`), Checker approved, recorded partial GRN (`GRN-5D-1-ba17`, qty `4`) and completion GRN (`GRN-5D-2-ba17`, qty `6`). Over-receipt (`qty=1` with `allow_over_receipt=false`) rejected with HTTP `400`.
5. **Vendor Bill & Three-Way Matching:** Converted `PO-5D-ba17` to draft `BILL-5D-ba17` with `tax_policy_reference="UAE-VAT-STD-5PCT"` (still `1` GL journal). `GET /three-way-match` returned `match_status="MATCHED"` (`auto_approved=false`, `exceptions=[]`). Checker approved bill (`2` GL journals).
6. **Payment Queues & Partial Allocations:**
   - **Receivables:** Over-allocation (`1600.00` > `1575.00`) rejected (`400`). Staged `1000.00` (`RCPT-ba17`), Maker submitted, Maker self-verify blocked (`403`), Checker verified (`3` GL journals; remaining AR = `575.00`).
   - **Payables:** Over-allocation (`900.00` > `840.00`) rejected (`400`). Staged `500.00` (`BPAY-ba17`), Maker submitted, Maker self-authorize blocked (`403`), Checker authorized (`4` GL journals; remaining AP = `340.00`).
7. **Tenant Isolation & Maker/Checker:** Tenant C probes against `biz_a` (customers, quotations, trial-balance, customer POST) all returned `403`. Maker self-approval on Quotation, Sales Order, Invoice Issue, PO, Vendor Bill, Invoice Payment Verify, and Bill Payment Authorize all returned `403`.

---

## 4. Independent Accounting Reconciliation (`biz_a`)

| Statement / Check | Expected (Independent Calculation) | Observed (NEXUS Staging API) | Status |
| :--- | :--- | :--- | :---: |
| **Journal Debits = Credits** | 4 balanced journals (`1575`, `840`, `1000`, `500`) | `4` journals, all `DR == CR` | **PASS** |
| **Trial Balance** | `Total Debits = 3915.00`, `Total Credits = 3915.00` | `3915.0000 == 3915.0000`, `is_balanced=true` | **PASS** |
| **Cash (`1020`)** | `+1000.00 - 500.00 = 500.00` DR | `net_debit = 500.0000` | **PASS** |
| **Accounts Receivable (`1100`)** | `1575.00 - 1000.00 = 575.00` DR | `net_debit = 575.0000` | **PASS** |
| **Accounts Payable (`2010`)** | `840.00 - 500.00 = 340.00` CR | `net_credit = 340.0000` | **PASS** |
| **VAT Output (`2210`) / Input (`2220`)** | Output `75.00` CR / Input `40.00` DR | `75.0000` CR / `40.0000` DR | **PASS** |
| **Income Statement** | Revenue `1500.00`, Expense `800.00`, Net Income `700.00` | `net_revenue=1500.0000`, `opex=800.0000`, `net_income=700.0000` | **PASS** |
| **Balance Sheet** | Assets `1115.00` = Liab `415.00` + Equity `700.00` | `total_assets=1115.0000 == total_liab_eq=1115.0000`, `is_balanced=true` | **PASS** |
| **Cash Flow Statement** | Operating `+1000.00 - 500.00 = +500.00` | `net_change_in_cash=500.0000`, `ending_cash_balance=500.0000` | **PASS** |

---

## 5. Playwright Browser UI Acceptance (`http://127.0.0.1:3001`)

- **WP-5D UI Suite (`5/5` passed, `0` console errors, `0` HTTP 5xx):**
  - `UI-1`: Authenticated login to synthetic staging business `WP5D Synthetic Biz ba17b5d3`.
  - `UI-2`: Master Data (`C5D-ba17`, `SKU5D-ba17`) rendered in `/finance?tab=master_data`.
  - `UI-3`: Commercial (`QT-5D-ba17`), Purchasing (`PO-5D-ba17`), and Three-Way Match (`Run Three-Way Match`) rendered in `/finance?tab=commercial`.
  - `UI-4`: Receivables (`INV-5D-ba17`) and Payables (`BILL-5D-ba17`) payment queues persisted in UI.
  - `UI-5`: GL Income Statement (`1,500.00`, `700.00`), Balance Sheet (`Balanced (A = L + E)`), Cash Flow (`Ending Cash Balance`), and Trial Balance (`3,915.00`, `Balanced (DR = CR)`) rendered accurately.

---

## 6. Remaining Non-Blocking Test Findings

1. **`backend/tests/e2e/test_wp4a_financial_statements_e2e.py`:** Calls `GET /api/v1/finance/{biz_id}/accounts` (returns `404`; the live endpoint is `/chart-of-accounts`).
2. **`backend/tests/e2e/test_wp4d_payment_queues_e2e.py`:** Attempts to self-issue an invoice as the same Maker user (`POST /invoices/{id}/issue`), which is correctly rejected (`403`) by `STRICT_DUAL_CONTROL` on staging.
3. **Safety Boundary Confirmation:** Scheduler remained disabled (`CONTINUOUS_SCHEDULER_ENABLED=false`), no external emails/WhatsApp/LLM calls were triggered, and no production systems were touched.
