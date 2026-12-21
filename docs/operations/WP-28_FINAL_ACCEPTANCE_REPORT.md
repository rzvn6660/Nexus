# WP-28 — Final Acceptance Report (WP-28 + WP-28.1 + WP-28.2)

Date: 2026-12-21
Baseline Commit: `a2732b8` (`main` == `origin/main`, uncommitted local WP-28/28.1/28.2 changes)
Environment: **Disposable `pgvector/pgvector:pg16` (tmpfs, `127.0.0.1:5448`, default `bridge`)**

---

## Overall Decision: **PASS (Live Disposable PostgreSQL Synthetic Scope)**

All WP-28, WP-28.1, and WP-28.2 acceptance criteria are verified on live PostgreSQL 16 with zero unresolved P1/P2 defects.

*(Real `NEXUS Internal Pilot` opening-balance activation remains **`NO-GO`** pending WP-24 signed source evidence; public SaaS readiness is not claimed.)*

---

## 1. Summary of Verified Outcomes

| Phase | Outcome | Key Evidence |
|---|---|---|
| **WP-28** | **4 real P1 PG bugs caught & fixed** | `audit_sequence` flush + `FOR UPDATE`; `bank_account_id` resolved GL FK persisted; `JV` numbering `FOR UPDATE`; `Invoice`/`BankRecon` `FOR UPDATE`; unmocked `record_isolated_security_audit` persistence verified in independent PG session |
| **WP-28.1** | **All 4 concurrency races return `[200, 400]`** | Added `FOR UPDATE` on `OpeningBalanceBatch` and `BillPayment`/`VendorBill`; fixed `BLE001`; `ob=[200, 400]`, `bp=[200, 400]`, `inv_overalloc=[200, 400]`, `bank_recon=[200, 400]`; zero `500`s, zero duplicates, zero over-allocations |
| **WP-28.2** | **Explicit `forced: true/false` in `PERIOD_CLOSE` audit** | Independent PG session verified `ord_forced=False` (`2027-02`) and `frc_forced=True` (`2027-03`), Viewer/Checker/Owner RBAC, and post-close posting rejection (`400`) |

## 2. Final Verification Counts

- **Alembic:** `001_phase2_retail_schema` → **`043_wp16_finance_operations (head)`** (exit `0`).
- **Live PostgreSQL 16 Suite** (`test_wp28_postgresql_hardening.py`): **`4 passed, 1 warning in 12.92s`**.
  - Total posted GL (`test_wp28_pg_full_lifecycle`): `12` journals (`11` in `2027-01` + `1` OB dated `2026-12-31`), **`327,150.0000` Dr = `327,150.0000` Cr** (`Variance = 0.0000`).
  - VAT: `2210` Output VAT = `4,400.0000` Cr; `2220` Input VAT = `200.0000` Dr.
  - Concurrency tenant: **`288,300.0000` Dr = Cr**; `amount_paid=700.0000`, `balance_due=350.0000`, `POSTED` receipts = `1`.
- **Finance Regression Suite (SQLite):** **`44 passed, 1 warning in 42.18s`**.

## 3. Remaining Open Items (Outside WP-28)
- `WP25-UNT-06` (**P2**): WP-26 live browser/UI acceptance (`PATCH /vendor-bills/{id}` & `FinanceBankAccount.id`) → **WP-29**.
- `WP24-01..03` (**P1 External**): Real `NEXUS Internal Pilot` signed opening-balance source evidence, bank statement, UAE VAT policy, and explicit written activation authorization.
- Pre-existing Ruff style warnings in legacy finance service files (separate hygiene PR).

## 4. Safety Confirmation
- Staging (`nexus_postgres_staging`, `5433`), production, real `NEXUS Internal Pilot`, scheduler, and external LLM settings untouched.
- Zero commits, pushes, or deployments performed; disposable PostgreSQL container removed.
