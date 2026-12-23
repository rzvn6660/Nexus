# WP-30K — Playwright Navigation Regression Fix

Date: 2026-12-22
Branch / Baseline: `main` at `901ccd6` (`feat(finance): complete internal pilot usability improvements`)
Status: **TEST SELECTORS FIXED & VERIFIED STATICALLY — LIVE E2E SERVERS NOT RUNNING (`5 skipped`)**

## 1. Root Cause

WP-30C grouped the 33 Finance Brain tabs into 4 categories (`data-testid="finance-category-<id>"` and `data-testid="finance-tab-<id>"`), and WP-30D renamed 3 overlapping tab labels (`Invoices & AR` → `Invoices`, `Receivables (AR)` → `AR Aging & Statements`, `Accruals & Prepayments` → `Expense Accruals`). Two pre-existing Playwright E2E suites still clicked flat-strip buttons using old labels without selecting the owning category first.

Zero application code changes were required — WP-30C already added stable `data-testid` attributes on every category and tab button.

## 2. Files Changed (WP-30K)

**Modified tracked files (2 test files + CHANGELOG):**
- `backend/tests/e2e/test_wp1_browser_e2e.py`
- `backend/tests/e2e/test_wp4c_master_data_e2e.py`
- `CHANGELOG.md`

**New file (1 doc):**
- `docs/operations/WP-30K_PLAYWRIGHT_REGRESSION_FIX.md`

*(The other 3 E2E suites — `test_wp4a_financial_statements_e2e.py`, `test_wp4d_payment_queues_e2e.py`, and `test_wp4e_commercial_e2e.py` — navigate via `?tab=...` deep links and were unaffected.)*

## 3. Old vs Corrected Selectors

### `backend/tests/e2e/test_wp1_browser_e2e.py`
| Old Selector | New Selector + Assertion |
|---|---|
| `page.get_by_role("button", name="Receivables (AR)").click()` | `finance-category-daily_operations` click; assert `finance-tab-invoices` text == `"Invoices"`; assert `finance-tab-receivables` text == `"AR Aging & Statements"`; click `finance-tab-receivables` |
| `page.get_by_role("button", name="Payables (AP)").click()` | `finance-tab-payables` click |
| `page.get_by_role("button", name="Accruals & Prepayments").click()` | Assert `finance-tab-accruals` text == `"Expense Accruals"`; click `finance-tab-accruals` |
| `page.get_by_role("button", name="Tax & FX").click()` | `finance-category-setup_foundation` click; click `finance-tab-tax_fx` |
| `page.get_by_role("button", name="Period Close").click()` | `finance-category-close_reporting` click; click `finance-tab-periods` |

### `backend/tests/e2e/test_wp4c_master_data_e2e.py`
| Old Selector | New Selector + Assertion |
|---|---|
| `page.get_by_role("button", name="Receivables (AR)").click()` | `finance-category-daily_operations` click; assert `finance-tab-invoices` text == `"Invoices"`; assert `finance-tab-receivables` text == `"AR Aging & Statements"`; click `finance-tab-receivables` |

## 4. Verification Results (Exact Commands & Outcomes)

| Command | Result | Exit Code |
|---|---|---:|
| Stale label scan across `backend/tests/e2e/` | `STALE_E2E_LABELS=0` | `0` |
| `ruff check backend/tests/e2e/test_wp1_browser_e2e.py backend/tests/e2e/test_wp4c_master_data_e2e.py` | `All checks passed!` | `0` |
| `python -m py_compile` on both modified E2E files | Clean | `0` |
| `pytest backend/tests/e2e -v` | Collected `5` items, **`5 skipped`** (`127.0.0.1:4173` / `127.0.0.1:8101` disposable E2E servers not running) | `0` |
| `npm test` (in `frontend/`) | **PASS** — `8/8` Vitest files, `54/54` tests (`14.81s`) | `0` |
| `npm run type-check` (in `frontend/`) | **PASS** (`tsc --noEmit`) | `0` |
| `git diff --check` | **PASS** (CRLF/LF warnings only) | `0` |

## 5. Limitation & Commit Readiness

- **Live browser E2E note:** Both disposable E2E server ports (`4173` frontend, `8101` backend) are closed (`ECONNREFUSED`), so the 5 Playwright tests skipped cleanly rather than running against a live server. Re-run `pytest backend/tests/e2e -v` in CI or when disposable E2E servers are booted.
- **No app code changes:** All 33 tab IDs, categories, and RBAC permissions are untouched; `npm run build` unchanged from `901ccd6`.
- **Commit readiness:** Ready for a small selective local commit of the **4** WP-30K files (`backend/tests/e2e/test_wp1_browser_e2e.py`, `backend/tests/e2e/test_wp4c_master_data_e2e.py`, `CHANGELOG.md`, `docs/operations/WP-30K_PLAYWRIGHT_REGRESSION_FIX.md`) once authorized. All unrelated untracked files remain preserved and excluded.
- **Boundaries honored:** Zero commits, pushes, deployments, migrations, database changes, financial postings, or scheduler/LLM activation.
