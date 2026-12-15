# NEXUS WP-6 — Stabilization and Internal Readiness Report

**Date:** 2026-12-15  
**Environment:** `nexus-staging` (`http://127.0.0.1:8001`, `http://127.0.0.1:3001`, `nexus_staging_db` @ `042_commercial_and_purchasing_workflows`)  
**Baseline Commit:** `b6bfef8` (`c04b04d` deployed)  
**Overall Decision:** **CONDITIONAL GO** (Internal / Private-Network Staging & Pilot Operation) | **NO-GO** (Public SaaS)

---

## 1. Stabilization Fixes & Verification Results

### 1.1 E2E Test Fixes (`backend/tests/e2e/`)
1. **`test_wp4a_financial_statements_e2e.py`:**
   - Updated COA lookup from `/accounts` (`404`) to `/coa` (`200`).
   - Updated `POST /journals` payload to include required `entry_date`.
   - Provisioned an authorized separate checker (`OrganizationMembership` `role="admin"`) via `E2E_DATABASE_URL` / `DATABASE_URL`, verifying Maker self-post is blocked (`403`) and Checker post succeeds (`200`).
   - Updated post-reload check to confirm clearing `nexus_business_id` re-hydrates the user's authorized business (never `biz-pilot-001`).
2. **`test_wp4d_payment_queues_e2e.py`:**
   - Provisioned a separate authorized checker (`OrganizationMembership` `role="admin"`) via `E2E_DATABASE_URL` / `DATABASE_URL`, verifying Maker self-issue is blocked (`403` under `STRICT_DUAL_CONTROL`) and Checker issue succeeds (`200`).

### 1.2 Suite Execution Summary
| Check | Result | Notes |
| :--- | :---: | :--- |
| `test_wp4d_payment_queue_persistence_and_allocation_e2e` (staging) | **1 passed** | Verified in `task-11148` (Maker `403`, Checker `200`, UI queue persistence); a subsequent back-to-back run (`task-11169`) hit `429 Too Many Requests` on `/api/v1/auth/signup` due to staging's IP rate limiter |
| `test_wp4a_gl_financial_statements_browser_e2e` (staging) | **1 passed** | Verified in `task-11169` (`GET /coa`, dual-control journal post, IS/BS/CF/TB UI) |
| `test_wp4c_master_data_e2e.py` & `test_wp4e_commercial_e2e.py` (staging) | **2 passed** | Verified in WP-5D (`task-11092`) |
| WP-5D API & Accounting Acceptance (`wp5d_api_acceptance.py`) | **13/13 passed** | Full commercial, purchasing, 3-way match, queues, GL statements, Maker/Checker, Tenant Isolation |
| WP-5D Playwright UI Acceptance (`wp5d_ui_acceptance.py`) | **5/5 passed** | 0 console errors, 0 HTTP 5xx |
| Ordinary Backend Pytest Suite (CI exclusions) | **2076 passed, 125 skipped, 0 failed** | 125 skipped require `REQUIRE_POSTGRES=true` disposable PostgreSQL; `0` failures in `13m36s` |
| Ruff Check (modified files) | **Passed** | `All checks passed!` on `test_wp4a_financial_statements_e2e.py` & `test_wp4d_payment_queues_e2e.py` (repo-wide `ruff check backend` reports 4574 pre-existing lint items) |
| Evaluation Benchmark (`evaluation.runner --all --compare-baseline`) | **BASELINE PASS** | 57 cases evaluated |
| Frontend Build (`tsc && vite build`) | **Passed** | Built cleanly in `5.92s` (`frontend/package.json` has `build` and `type-check`, no `test` script) |

---

## 2. Readiness Assessment by Target

### 2.1 Verified Working Capabilities
- **Authentication, RBAC & Tenant Isolation:** JWT auth, `OrganizationMembership` role checks (`owner`/`admin`/`member`), cross-tenant `403` isolation, signup rate limiting (`429`).
- **Maker/Checker Governance (`STRICT_DUAL_CONTROL`):** Self-approval blocked (`403`) across Quotations, Sales Orders, Invoice Issue, Purchase Orders, Vendor Bills, Invoice Payment Verify, Bill Payment Authorize, and Manual Journal Post.
- **Commercial & Purchasing Workflows (Migration 042):** Customer/Product/Supplier CRUD, Quotations -> Sales Orders -> Draft Invoices, Purchase Orders -> Partial/Full GRNs (over-receipt blocked) -> Draft Vendor Bills -> Three-Way Match (`MATCHED`), tax-evidence enforcement (`tax_policy_reference`).
- **Payment Queues & Accounting:** Persistent AR/AP payment queues, partial allocations, over-allocation rejection (`400`), GL-backed Trial Balance, Income Statement, Balance Sheet, and Cash Flow Statement reconciling to the penny.
- **Safety Controls:** `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `WHATSAPP_PROVIDER_URL=None`, `SMTP_HOST=None` verified on `nexus_scheduler_staging` and `nexus_backend_staging`.

### 2.2 Remaining Known Limitations
1. **Backups:** Encrypted staging backup (`nexus_pilot_20261208_124935.dump.enc`) and `age` key escrow (`staging_backup_key.age`) exist, but automated off-site replication (WP-3) is not yet deployed (`LOCAL_ONLY_REQUIRES_EXTERNAL_REPLICATION`).
2. **Team Management UI:** No public self-serve UI/API endpoint exists to invite/assign a second `admin` Checker to an organization; dual-control memberships require DB/admin provisioning.
3. **Test Environment Coverage:** 125 PostgreSQL-gated backend tests were skipped locally (covered by GitHub Actions PostgreSQL 16 job); `frontend/package.json` has no automated unit-test script.
4. **Staging Rate-Limit Sensitivity:** Running multiple `/api/v1/auth/signup` E2E tests back-to-back from the same host IP triggers `429` rate limits in Redis.

### 2.3 Target Readiness Verdicts
- **Staging Readiness:** **GO** — Healthy, migration `042` applied, all core workflows and UI verified.
- **Local / Private-Network Deployment Readiness:** **CONDITIONAL GO** — Suitable for controlled internal company operation on a private network once (a) off-site backup replication is scheduled/verified and (b) Maker/Checker user accounts are provisioned per business.
- **Public SaaS Readiness:** **NO-GO** — Not verified for public multi-tenant SaaS (missing automated off-site WORM backups, self-serve user/role invitation flow, public ingress/WAF hardening, and production load/observability certification).

---

## 3. Retained Synthetic Staging Businesses (Non-Destructive)

Per immutability rules, posted GL journals and chained `FinancialAuditEvent` records were **not** deleted. `41` synthetic test businesses remain isolated in `nexus_staging_db`:
- `biz_wp2b_soak_a`, `biz_wp2b_soak_b` (WP-2B soak)
- `WP5D Synthetic Biz *`, `WP5D Checker Biz *`, `WP5D BizC *` (25 businesses from WP-5D API/accounting acceptance)
- `WP4A Biz *`, `WP4C Biz *`, `WP4D Biz *`, `WP4E Biz *` (14 businesses from Playwright E2E runs)

Existing demo and non-synthetic business records remain unmodified.

---

## 4. Operational Steps: Starting & Using Staging

1. **Start/Verify Staging Stack (Scheduler Dormant):**
   ```powershell
   docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d
   docker ps --filter "name=nexus_"
   ```
2. **Health & Readiness Checks:**
   - Backend Readiness: `GET http://127.0.0.1:8001/api/v1/health/ready` (`"status": "ready"`)
   - Frontend UI: `GET http://127.0.0.1:3001` (`HTTP 200`)
   - OpenAPI Docs: `http://127.0.0.1:8001/docs`
   - Mailpit Sandbox UI: `http://127.0.0.1:8025`
3. **Safety Verification (Before Any Testing):**
   Confirm `CONTINUOUS_SCHEDULER_ENABLED=false` on `nexus_scheduler_staging` and `LLM_ALLOW_EXTERNAL_CALLS=false` on `nexus_backend_staging`.
