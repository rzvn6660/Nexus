# WP-19 — Acceptance Matrix

| # | Requirement | Verification Method | Result |
|---|---|---|---|
| 1 | `1310` (`ASSET`) & `2150` (`LIABILITY`) idempotent creation | `test_wp19_coa_and_viewer_hardening.py` | **PASS** |
| 2 | Re-running `ensure-control-accounts` creates 0 duplicates / 0 extra audits | `test_wp19_coa_and_viewer_hardening.py` | **PASS** |
| 3 | `COA_CONTROL_MAPPINGS` data-quality warning clears (`PASS`) | `test_wp19_coa_and_viewer_hardening.py` | **PASS** |
| 4 | Advances & Prepayments read endpoints resolve cleanly | `test_wp19_coa_and_viewer_hardening.py` + `test_wp16_finance_operations.py` (5/5) | **PASS** |
| 5 | Viewer & cross-tenant blocked (`403`) on `ensure-control-accounts` & `health-radar` | `test_wp19_coa_and_viewer_hardening.py` + `test_r0_finance_authorization_and_identity.py` (7/7) | **PASS** |
| 6 | Frontend `FinanceBrainPage` skips `POST /health-radar` for Viewer, preserves Owner/Admin | `financePermissions.test.ts` (4/4 Vitest), `tsc --noEmit`, `vite build` | **PASS** |
| 7 | Financial truthfulness & zero-fallback checks | `node --test frontend/src/utils/financialTruthfulness.test.ts` (5/5) | **PASS** |
| 8 | Backend regression & Ruff lint | `pytest` (16/16 passed), `ruff check` passed | **PASS** |
| 9 | Live staging deployment & staging Playwright re-verification | Pending CI & explicit deployment authorization | **PENDING** |
