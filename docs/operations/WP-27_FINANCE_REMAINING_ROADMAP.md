# WP-27 — Finance Remaining Work Roadmap

Date: 2026-12-21
Baseline: `main` == `origin/main` == `a2732b8` (`WP-26` pushed)
Status: **Planning Only — No Execution Authorized Yet (Evidence Clarified in WP-27.1)**

This roadmap strictly separates **Track A (Synthetic & Platform Verification)** from **Track B (Real Internal Pilot Accounting Activation)**. Progress on Track A **never** authorizes Track B. PostgreSQL locking/audit persistence (`WP25-UNT-07`), WP-26 live browser/UI acceptance (`WP25-UNT-06`), and real pilot opening balances (`WP24-01..03`) remain unverified/blocked.

---

## Track A — Synthetic & Platform Verification

### 1. WP-28 — PostgreSQL & End-to-End Synthetic Hardening (`P2`)
- **Scope:**
  - Run WP-25/WP-26 tests (or focused PG integration tests) against a disposable PostgreSQL container (NOT staging/pilot).
  - Verify `record_isolated_security_audit` actually persists `SOD_VIOLATION_BLOCKED` rows on `BillPayment` after rollback.
  - Tighten WP-25 assertions for: end-to-end period close + post-close posting rejection (`WP25-UNT-05`), Income Statement & Cash Flow consistency after all Jan 2027 entries, and a VAT control-account summary check (`2210` / `2220`).
  - Test concurrent double-approval / double-payment behavior under PostgreSQL locking.
- **Dependencies:** Local disposable PostgreSQL test DB.
- **Acceptance Criteria:** All assertions pass on PostgreSQL with persisted audit rows, balanced GL (`Dr == Cr`), zero double-postings, and clean Ruff.
- **Risks:** Timing/lock contention differences vs SQLite.

### 2. WP-29 — Controlled Staging Deployment & UI Verification of WP-26 (`P2`)
- **Scope:**
  - Deploy `a2732b8` (or later WP-28 commit) to staging **only after explicit user authorization** and fresh encrypted backup.
  - Verify UI / Playwright flows for PO-to-bill conversion with `tax_policy_reference`, draft vendor bill `PATCH` before approval, and `FinanceBankAccount.id` selection on advances/prepayments (`WP25-UNT-06`).
  - Confirm `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`, and zero pilot GL mutations.
- **Dependencies:** Explicit deployment approval + backup + WP-28 (recommended before deploy).
- **Acceptance Criteria:** 0 console/page/5xx/unexpected-403 errors; staging invariants unchanged (`36` pre-existing non-pilot GL rows, `0` pilot OB batches, `alembic_version = 043_wp16_finance_operations`).
- **Risks:** Frontend may need a small follow-up if it does not yet expose `tax_policy_reference` on PO conversion / draft bill edit.

### 3. WP-30 — Code Hygiene & Minor Edge-Case Cleanup (`P3`, Optional)
- **Scope:**
  - Re-check `FinanceBankAccount.is_active` at advance/prepayment approval time (optional hardening).
  - Clean pre-existing Ruff warnings in `schemas/finance.py`, `payables_service.py`, and `finance.py` (`B008`/`E501`/`F401`) only if prioritized as a dedicated hygiene PR.
- **Dependencies:** None (independent).
- **Acceptance Criteria:** Zero new regressions; Ruff clean on touched files.

---

## Track B — Real `NEXUS Internal Pilot` Accounting Activation (`BLOCKED — NO-GO`)

Requires **all** external prerequisites from WP-24 before any live posting occurs:

| Step | Package | Dependency | Acceptance Criteria |
|---|---|---|---|
| B1 | **Source Evidence Intake (`WP24-01`)** | Owner supplies signed `2026-12-31` Trial Balance, AR/AP aging, advances, prepayments, inventory, FA register, loans, and equity schedules | Stored in restricted location; 100% traced, zero estimated figures |
| B2 | **Bank Account & Statement (`WP24-02`)** | Owner supplies operating bank account details + `2026-12-31` statement | Registered in `finance_bank_accounts` linked to `1020` (`AED`); statement matches TB |
| B3 | **UAE VAT Configuration (`WP24-03`)** | Owner supplies FTA TRN, `2026-12-31` VAT balance, and approves `0.050000` policy (`2210`/`2220`) | Active `finance_tax_policies` row approved independently |
| B4 | **Opening Balance Posting & Cutover** | B1–B3 complete + explicit written activation authorization | Maker/Checker OB batch posted balanced; Trial Balance = source TB (`variance = 0.0000`); AR/AP/Bank/FA/VAT reconcile to GL |

---

## Recommended Sequencing

```mermaid
flowchart LR
  A1["WP-28: PG & Hardening (P2)"] --> A2["WP-29: Staging UI Verification (P2)"]
  A2 --> A3["WP-30: Hygiene (P3, Optional)"]
  B1["WP24-01..03: Real Pilot Evidence (P1)"] --> B4["B4: Pilot OB Activation (Written Auth Required)"]
```

- Track A can proceed safely at any time using disposable synthetic environments.
- Track B stays **`NO-GO`** until B1–B3 are supplied and written activation authorization is granted.
- Public SaaS / external customer onboarding remains **out of scope** and requires separate security, compliance, and load-testing work packages.
