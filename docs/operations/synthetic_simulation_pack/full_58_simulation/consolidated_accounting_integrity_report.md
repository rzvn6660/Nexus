# NEXUS — 58-Business Consolidated Synthetic Accounting Integrity Report

**Simulation Date:** 2026-12-04  
**Environment:** Isolated Disposable SQLite In-Memory DB (`nexus_postgres_staging_r7_data` untouched)  
**Provenance:** `SYNTHETIC` (`is_real_accounting_evidence = False`)

---

## 1. Scope & Profile Coverage

- **Total Simulated Businesses:** `58` (`54 SMALL`, `3 MEDIUM`, `1 COMPLEX`)
- **Dataset & Manifest:**
  - `docs/operations/synthetic_simulation_pack/full_58_simulation/manifest_58_businesses.json`
  - `docs/operations/synthetic_simulation_pack/full_58_simulation/synthetic_datasets_58.json`
- **Real Staging DB Confirmation:** `businesses = 58`, `finance_journal_entries = 0` (zero synthetic records written to `nexus_postgres_staging_r7_data`; zero real Quality Gate `BLOCKED` states cleared).

## 2. Accounting & Security Verification Results

| Control / Scenario | Scope | Verified Result |
| --- | --- | --- |
| **Pre-Cutover Boundary** | All `58` businesses | **PASS** — `UNINITIALIZED_PRE_028_GL`, `reconciliation_healthy=False`, Quality Gate `BLOCKED`. |
| **Double-Entry Trial Balance & Ledger Chain** | All `58` businesses | **PASS** — `Dr == Cr`, `cutover_verified=True`, `verify_business_ledger_chain` == `VALID`. |
| **Subledger / Control Agreement** | All `58` profiles (`SMALL`/`MEDIUM`/`COMPLEX`) | **PASS** — `AR == 1100`, `AP == 2010`, `Inventory == 1210`, `FA == 1500/1700`, `VAT == 2210/2220`. |
| **Bank Reconciliation & Duplicate Guard** | All `58` businesses | **PASS** — CSV statement imported + duplicate SHA-256 rejected (`DuplicateStatementImportError`). |
| **Period-End Pre-Close & FX Rates** | Spot-checked across profiles | **PASS** — `PeriodClosingService.run_pre_close_checks` + `TaxAndFxService.record_exchange_rate` succeeded. |
| **Maker / Checker & Cross-Tenant Isolation** | Cross-org & self-approval | **PASS** — `403` on cross-tenant HTTP access and `403` on Maker self-approval. |
| **Audit Immutability** | `FinancialAuditEvent` | **PASS** — Mutation raised `AuditImmutabilityError`. |
| **Negative Scenarios** | `UNBALANCED_TB`, `MISSING_EVIDENCE`, `INVALID_COA_MAPPING`, `BANK_VARIANCE` | **PASS** — All rejected or flagged cleanly. |

## 3. Regression Suite Execution

- **Command:** `pytest` across 8 suites (`test_full_58_business_synthetic_simulation.py`, `test_synthetic_evidence_and_pilot_cutover.py`, `test_legacy_pre028_gl_cutover.py`, `test_r0_finance_authorization_and_identity.py`, `test_r1_ledger_integrity_and_maker_checker.py`, `test_r2_financial_truth_and_bi.py`, `test_r4_four_pillar_integration.py`, `test_r5_essential_accounting.py`)
- **Result:** **`43 / 43 PASSED`** (`118.43s` total).
- **Lint (`ruff check`):** **`All checks passed!`**.
