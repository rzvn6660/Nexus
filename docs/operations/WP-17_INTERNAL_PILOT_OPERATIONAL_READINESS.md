# WP-17 — Internal Pilot Operational Readiness Report

Date: 2026-12-18  
Baseline Deployment: `ede5f60cedb133055835177ab3a87d0b49f43059` (CI #115 `50244365959` PASSED)  
Environment: **NEXUS Staging (`127.0.0.1:8001` / `127.0.0.1:3001` / `nexus_staging_db`)**  
Final Decision: **CONDITIONAL GO**

---

## 1. Executive Summary
NEXUS has been assessed end-to-end across all 22 core modules, commercial-to-cash, procure-to-pay, payment allocation, bank reconciliation, GL-backed financial statements, RBAC/Maker-Checker security, and browser UI usability.

- **What Works:** End-to-end Quotation → Sales Order → Invoice → Credit Note / Customer Advance → Multi-Invoice Payment → Bank Reconciliation → Trial Balance / Income Statement / Balance Sheet / Cash Flow reconciles to the penny (`1100 AR`, `2010 AP`, `2150 Customer Advances`, `1310 Vendor Prepayments`, `1020 Operating Bank`). Maker/Checker SoD, Viewer read-only enforcement, cross-tenant isolation, immediate membership revocation, last-owner protection, and closed-period locks all passed. All 19 Playwright UI routes rendered with `0` console errors, `0` page errors, `0` HTTP 5xx, and `0` hardcoded fallback figures.
- **What Was Fixed in WP-17:**
  1. `WP17-P1-01`: Same-day partial allocation / refund `source_id` collision in `AdvancesPrepaymentsService`.
  2. `WP17-P1-02`: `DRAFT` invoice/bill inclusion in `get_customer_statement` and `get_supplier_statement` causing subledger-to-GL mismatch.
- **Why CONDITIONAL GO (not unconditional GO):**
  1. Two P1 fixes (`advances_prepayments_service.py`, `receivables_service.py`) are verified locally (`25/25` regression tests + Ruff) and must be pushed, CI-cleared, and deployed to staging before live pilot transactions use same-day partial advance/prepayment allocations or customer/supplier statements.
  2. `NEXUS Internal Pilot` (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`) still has `COA_INITIALIZED_AWAITING_OPENING_BALANCE` (`38` accounts, `0` opening balance batches) and `INV-SO-QT-MC-003` in `DRAFT`; pilot operations remain restricted to internal private-network use with scheduler and external LLM calls disabled.

## 2. Supporting Deliverables
- [WP-17_MODULE_ACCEPTANCE_MATRIX.md](file:///c:/Users/rizvi/nexus/docs/operations/WP-17_MODULE_ACCEPTANCE_MATRIX.md)
- [WP-17_FINANCIAL_INTEGRITY_REPORT.md](file:///c:/Users/rizvi/nexus/docs/operations/WP-17_FINANCIAL_INTEGRITY_REPORT.md)
- [WP-17_SECURITY_AND_RBAC_REPORT.md](file:///c:/Users/rizvi/nexus/docs/operations/WP-17_SECURITY_AND_RBAC_REPORT.md)
- [WP-17_ISSUE_REGISTER.md](file:///c:/Users/rizvi/nexus/docs/operations/WP-17_ISSUE_REGISTER.md)

## 3. Automated Test & Staging Evidence
- `backend/tests/test_wp17_e2e_finance_acceptance.py`: **1/1 passed** (full Phase 2A–2E + Phase 3 E2E lifecycle).
- `backend/tests/test_wp16_finance_operations.py`: **5/5 passed**.
- `backend/tests/test_wp15_invoice_lifecycle.py`: **2/2 passed**.
- `backend/tests/test_r0_finance_authorization_and_identity.py`: **7/7 passed** (149 finance routes, 179 total).
- `backend/tests/test_config.py`: **10/10 passed** (Alembic chain `043_wp16_finance_operations`).
- Ruff on modified WP-17 files: **All checks passed**.
- Playwright UI Audit (`http://127.0.0.1:3001`, 19 routes): **0 console errors, 0 page errors, 0 HTTP 5xx, 0 fallback literals**.

## 4. Before / After Financial Safety Invariants (`nexus_staging_db`)
| Invariant | Before WP-17 | After WP-17 | Status |
| --- | --- | --- | --- |
| `alembic_version` | `043_wp16_finance_operations` | `043_wp16_finance_operations` | UNCHANGED |
| `INV-SO-QT-MC-003` | `DRAFT \| 10.0000` | `DRAFT \| 10.0000` | UNCHANGED |
| `finance_journal_entries` | `36` | `36` | UNCHANGED |
| `finance_opening_balance_batches` | `0` | `0` | UNCHANGED |
| Pilot COA (`68cda3df-...`) | `38` | `38` | UNCHANGED |
| `finance_audit_events` | `248` | `248` | UNCHANGED |
| Encrypted Backup | `nexus_pilot_20261218_062441.dump.enc` (`F7B473C5...`) | Verified | UNCHANGED |

## 5. Recommended Next Work Package
- **WP-17.1 (or WP-18 Pre-Pilot Deployment):** Push the two WP-17 P1 fixes (`advances_prepayments_service.py`, `receivables_service.py`) + `test_wp17_e2e_finance_acceptance.py` to `origin/main`, verify CI green, and deploy updated backend image to staging (no migration needed).
