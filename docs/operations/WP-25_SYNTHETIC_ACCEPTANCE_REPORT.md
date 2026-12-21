# WP-25 — Synthetic Accounting Simulation Acceptance Report

Date: 2026-12-20
Baseline Commit: `72b77cd` (`main`, uncommitted local test & docs only)
Environment: **Disposable In-Memory SQLite (`sqlite:///:memory:` + `StaticPool`)**
Synthetic Tenant: **`NEXUS Demo Trading LLC (SYNTHETIC_TEST_ONLY_WP25)`** (`org_wp25_demo` / `biz_wp25_demo`, UAE / `AED` / `Asia/Dubai`)
Test File: [test_wp25_synthetic_accounting_simulation.py](file:///c:/Users/rizvi/nexus/backend/tests/test_wp25_synthetic_accounting_simulation.py)

---

## Decision: **CONDITIONAL PASS (Synthetic Simulation Only — 3 Gaps Subsequently Remediated in WP-26)**

The isolated end-to-end synthetic accounting lifecycle passes with balanced double-entry journals, enforced Maker/Checker separation, Viewer/RBAC denials, cross-tenant isolation, duplicate/idempotency protections, and audit event recording. No real pilot, staging, or production records were touched. See [WP-26_SYNTHETIC_FINANCE_GAP_REMEDIATION.md](file:///c:/Users/rizvi/nexus/docs/operations/WP-26_SYNTHETIC_FINANCE_GAP_REMEDIATION.md) for closure of `WP25-GAP-01`, `WP25-GAP-02`, and `WP25-GAP-03`.

**Condition / Scope:** This does **not** authorize live accounting activation for `NEXUS Internal Pilot` (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`), which remains **`NO-GO`** pending real opening-balance source evidence per WP-24.

---

## 1. Completed Synthetic Workflows

| # | Workflow | Status | Key Controls Verified |
|---|---|---|---|
| 1 | Opening Balances (`2026-12-31`) | **PASS** | Maker draft/submit, self-approve `403`, checker reject, resubmit rejected `400`, fresh batch approve-post `200`, duplicate blocked `400`, Balance Sheet `275,000.0000` = `40,000.0000` + `235,000.0000` |
| 2 | Sales Cycle (`QT → SO → INV-01`) | **PASS** | `10,000.00 + 5% VAT = 10,500.00`, checker invoice issue |
| 3 | Customer Receipt (`RCPT-01`) | **PASS** | Partial `5,250.00` draft → submit → self-verify `403` → checker verify `200` |
| 4 | Customer Credit Note (`CN-01`) | **PASS** | Unapplied `2,000.00 + 5% VAT = 2,100.00` → checker issue → manual apply (`allocated_amount = 2100.0000`, `remaining_credit = 0.0000`, `INV-01 balance_due = 3150.0000`) |
| 5 | Purchasing & 3-Way Match (`PO → GRN × 2 → BILL-01`) | **PASS** | `8 × 500.00 + 5% VAT`, partial receipts `4 + 4`, `match_status = MATCHED`; missing `tax_policy_reference` correctly blocked on approve (`400`) |
| 6 | Vendor Bill Approval & Posting (`BILL-02`) | **PASS** | Direct bill with `tax_policy_reference`, viewer `403`, foreign `403`, maker self-approve `403`, checker approve `200`, duplicate `400` |
| 7 | Supplier Payment (`BP-01`) | **PASS** | Partial `2,100.00` draft → submit → maker self-authorize `403` → checker authorize `200`, duplicate `400` |
| 8 | Vendor Prepayment (`VP-01`, `1310`) | **PASS** | `1,000.00` create → viewer/foreign `403` → checker approve → duplicate `400` → apply to `BILL-02` (`unapplied_balance = 0.0000`) |
| 9 | Customer Advance (`CA-01`, `2150`) | **PASS** | `1,500.00` create → viewer/foreign `403` → checker approve → duplicate `400` → apply to `INV-01` (`unapplied_balance = 0.0000`, `balance_due = 1650.0000`) |
| 10 | Bank Import, Matching & Recon Close (`1020`) | **PASS** | Viewer `403`, CSV import `4` rows, duplicate `409`, 4/4 matched to posted GL lines, recon session `unreconciled_difference = 0.0000`, `unmatched_count = 0`, submit → self-approve `403` → checker approve `APPROVED` |
| 11 | Fixed-Asset Capitalization & Depreciation (`FA4`) | **PASS** | Create `12,000.00 / 12 mo`, viewer/foreign `403`, checker capitalize `200`, duplicate `400`, depreciate period 1 (`1,000.0000`), repeat idempotent (same `journal_entry_id`), `/fixed-assets/reconciliation` `200` |
| 12 | Period-Close Validation (`2027-01`) | **PASS** | `pre-close-checks` `200`, viewer/foreign close `403`, checker close executed (`force=False`); if closed, duplicate close verified `400` |
| 13 | Management BI, KPIs, RBAC & Tenant Isolation | **PASS** | Net revenue `8000.0000`, `gross_margin_pct` & `current_ratio` non-null, `10` KPIs, viewer `POST /health-radar` `403`, foreign `GET /management-summary` `403`, `FinancialAuditEvent` count `≥ 3` |

---

## 2. Accounting Reconciliation Totals

- **Dynamic GL Invariant:** `SUM(JournalLine.debit_amount) == SUM(JournalLine.credit_amount)` asserted across all `POSTED` journal entries in SQLite.
- **Primary Posted Transaction Legs (AED):**
  - Opening Balances (`2026-12-31`): `285,000.0000`
  - Sales Invoice `INV-01`: `10,500.0000`
  - Customer Receipt `RCPT-01`: `5,250.0000`
  - Customer Credit Note `CN-01`: `2,100.0000`
  - Vendor Bill `BILL-02`: `4,200.0000`
  - Supplier Payment `BP-01`: `2,100.0000`
  - Vendor Prepayment `VP-01` (funding leg): `1,000.0000`
  - Customer Advance `CA-01` (funding leg): `1,500.0000`
  - Fixed Asset `FA4` Capitalization: `12,000.0000`
  - Fixed Asset `FA4` Depreciation (Period 1): `1,000.0000`
  - *(Plus balanced application/reclassification legs for `VP-01` → `BILL-02`, `CA-01` → `INV-01`, and `CN-01` → `INV-01`.)*
- **Bank Reconciliation (`1020`, `2027-01-01` to `2027-01-20`):** Opening `150,000.00` + `5,250.00` + `1,500.00` − `2,100.00` − `1,000.00` = **`153,650.0000`** (`unreconciled_difference = 0.0000`).
- **INV-01 Subledger Balance Due:** `10,500.00` − `5,250.00` (`RCPT-01`) − `2,100.00` (`CN-01`) − `1,500.00` (`CA-01`) = **`1,650.0000`**.

---

## 3. Verification Results

- `backend\.venv\Scripts\pytest.exe backend/tests/test_wp25_synthetic_accounting_simulation.py -v --tb=long` → **`1 passed in 2.13s`** (1 unrelated LangChain deprecation warning).
- Finance regression suite (`test_wp16_finance_operations.py`, `test_wp17_e2e_finance_acceptance.py`, `test_wp18_management_intelligence.py`, `test_wp19_coa_and_viewer_hardening.py`, `test_legacy_pre028_gl_cutover.py`, `test_r0_finance_authorization_and_identity.py`) → **`19 passed in 15.95s`**.
- `backend\.venv\Scripts\ruff.exe check backend/tests/test_wp25_synthetic_accounting_simulation.py` → **`All checks passed!`**.
- TypeScript & frontend build: **Not applicable** (no frontend files modified).

---

## 4. Safety Confirmation

- Real `NEXUS Internal Pilot` untouched.
- Staging and production databases untouched.
- No real company data, real identities, real payments, or external communications.
- `CONTINUOUS_SCHEDULER_AUTOSTART` and `LLM_ALLOW_EXTERNAL_CALLS` untouched (disabled).
- No paid services, commits, pushes, deployments, or staging migrations performed.
- All pre-existing untracked files preserved.
