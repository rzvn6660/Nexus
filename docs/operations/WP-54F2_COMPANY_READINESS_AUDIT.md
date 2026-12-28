# WP-54F2: Operational Gap Closure & Single-Company Readiness Audit

**Date:** 2026-12-28
**Git Baseline:** `main == origin/main == 815ec04bd81e33524fff4ef25d83d5dff573bb97` (CI `#141` `SUCCESS` across Backend, Frontend, and Playwright E2E)
**Staging Runtime:** `75c94fe` (`6/6` healthy, `056_tenant_rls_policies`, `19` RLS policies, `36` `finance_journal_entries` — untouched in WP-54F2)
**Authorization Boundary:** Local implementation and verification only. Zero commit, push, migration, staging restart/redeploy, or production changes performed.

---

## 1. Final Verdict

**`CONDITIONALLY READY`** (for a single company's controlled internal pilot with **calculation-only payroll** and **disabled live GL/accounting**).

**Why NOT `COMPANY READY` yet:**
1. The two WP-54F2 operational fixes (read-only `backups/` mount on staging `backend` and Nginx `/redoc` proxy returning strict `404`) are **implemented and tested locally**, not yet committed or redeployed to staging.
2. External production infrastructure remains unprovisioned: cloud KMS (`external_kms_verified=false`), offsite object-store replication (`offsite_verified=false`), immutable WORM retention (`worm_verified=false`), SMTP email delivery (`EMAIL_NOT_CONFIGURED`), centralized SIEM, WAF, and >100k-row load testing.
3. Live accounting/GL posting and payment execution remain intentionally **disabled** until separately authorized with external accounting sign-off.

---

## 2. Defects Fixed in WP-54F2 (Local — Uncommitted)

| Priority | Defect | Fix Implemented | File(s) |
|---|---|---|---|
| **P2** | `GET /api/v1/health/operations` reported `local_status=NOT_CONFIGURED` / `backup_count=0` inside staging because host `backups/` was not mounted | Added `BACKUP_ROOT=/app/backups` and read-only mount `../../backups:/app/backups:ro` on `backend` **only** (never `scheduler`, zero write/delete access, zero keys inside `backups/`) | [docker-compose.staging.yml](file:///c:/Users/rizvi/nexus/infra/staging/docker-compose.staging.yml) |
| **P2** | `summarize_local_backup_ops()` did not distinguish empty vs missing vs inaccessible dirs, nor explicitly expose `restore_verified=False` | Added `EMPTY` and `INACCESSIBLE` (`OSError` caught safely with warning log) states and explicit `restore_verified: False` so metadata visibility never implies restore capability | [backup_destination.py](file:///c:/Users/rizvi/nexus/backend/app/core/backup_destination.py) |
| **P2** | Nginx served `200` SPA fallback on `http://127.0.0.1:3001/redoc` because `location /redoc` was missing (only `/docs` and `/openapi.json` were proxied) | Added `location /redoc` proxying to `http://backend_api/redoc` so `/docs`, `/redoc`, and `/openapi.json` all return strict `404` when `API_DOCS_ENABLED=false` | [nginx.conf](file:///c:/Users/rizvi/nexus/infra/docker/nginx.conf) |
| **P2** | Missing regression coverage for empty/inaccessible backup dirs, `restore_verified=False`, Nginx `/redoc`, and Compose `:ro` mount | Added `test_54f2_backup_ops_empty_inaccessible_and_infra_wiring` | [test_wp54_operational_readiness.py](file:///c:/Users/rizvi/nexus/backend/tests/test_wp54_operational_readiness.py) |

---

## 3. Company Module Completion Matrix (Evidence-Backed)

| Module | CRUD | RBAC / Tenant Isolation | Persistence & Audit | Cross-Module / Automated Evidence | Readiness for 1-Company Daily Ops |
|---|---|---|---|---|---|
| **Finance & Accounting** | Full (read-only/draft; GL posting gated OFF) | `owner`/`admin`/SoD enforced | PG16 `finance_*`, `finance_audit_events` | `test_50g` + `test_51a_loan_request_rejection_lifecycle` (`REJECTED` vs `CANCELLED`, `0` unintended JEs) | **READY (Non-GL / Draft)** — live GL posting intentionally gated OFF |
| **Sales & CRM** | Full (customers, contacts, leads, opportunities, contracts, renewals) | Enforced (`organization_id`/`business_id` + RLS) | PG16 `crm_*` | `test_50g` Journey 1 (CRM → Contract → Project → BI) | **READY** |
| **Procurement & Suppliers** | Full (PR, approval, idempotent convert-to-PO, GRN, 3-way match) | Enforced + Maker/Checker | PG16 `procurement_*` + `finance_purchase_orders` | `test_51_pr_convert_to_po_and_grn_four_state_cost_semantics` + `test_50g` | **READY** |
| **Inventory & Warehouses** | Full (multi-warehouse, transfers, reservations, cycle counts) | Enforced + RLS | PG16 `inventory`, `finance_inventory_movements` | 4-state `classify_unit_cost` (`KNOWN`/`UNKNOWN`/`EXPLICIT_ZERO`/`NOT_APPLICABLE`) verified in `test_50c` & `test_51` | **READY** |
| **HR & Payroll** | Full (employees, leave, attendance, calculation-only payroll) | Fail-closed `owner`/`admin` masking on both HR BI endpoints | PG16 `hr_*` | `test_52a_empty_payroll_role_masking` & `test_52a_live_payroll_masked_across_all_hr_bi_endpoints` (`0` payroll SQL for non-privileged roles) | **READY (Calculation-Only)** — no payment execution |
| **Projects & Cost Mgmt** | Full (projects, tasks, milestones, timesheets, budgets) | Enforced + Maker/Checker | PG16 `prj_*` | `test_50g` Journey 1 & Journey 5 | **READY** |
| **Approvals & Maker/Checker** | Full (multi-stage workflows, delegations, approve/reject/return/cancel/withdraw/expire) | Strict SoD + bank-editor block | PG16 `apv_*` (immutable `apv_decisions`) | `test_50a`, `test_51_withdraw_expire_and_payroll_review_clearing` | **READY** |
| **BI & Reporting** | Full (Executive + domain BI, CSV exports) | Role-masked HR payroll + tenant isolation | SQL aggregates + 4-state cost honesty | `test_50c`, `test_50g`, `test_52a` | **READY** |
| **Organization & IAM** | Full (memberships, invitations, token revocation) | Owner-only suspend, last-owner protection | PG16 `organizations`, `organization_memberships`, hash-chained audit | `test_wp53_enterprise_security.py` + `test_wp14b_org_memberships.py` | **READY** |
| **Notifications** | Full (durable outbox/inbox, dedup, retry, dead-letter, 6-state summary) | `owner`/`admin` outbox summary, `403` viewer/cross-tenant | PG16 `ntf_outbox`, `ntf_inbox` | `test_50b`, `test_54_notification_outbox_summary_rbac_and_counts` | **CONDITIONAL** — `EMAIL_NOT_CONFIGURED` (in-app works; SMTP unprovisioned) |
| **Security & Operations** | Full (`/health/operations`, RLS `056`, AES-256-GCM backups) | `401` unauth ops health, `nexus_app` `NOSUPERUSER NOBYPASSRLS` | `19` RLS policies, encrypted local backups (`wp52d`/`wp53g`/`wp54c`) | `test_wp53_enterprise_security.py` + `test_wp54_operational_readiness.py` | **CONDITIONAL** — pending deploy of WP-54F2 + external KMS/offsite/WORM/SIEM/WAF |

---

## 4. Verification Results (WP-54F2 Actual Runs)

| Check | Command / Evidence | Result |
|---|---|---|
| **Backend Regression Suite** | `pytest test_wp54_operational_readiness.py test_wp53_enterprise_security.py test_wp50_release_blocker_closure.py test_wp51_workflow_reliability.py test_wp52a_hr_payroll_privacy.py test_config.py -v --tb=short` | **`35/35 PASSED`** (`36.32s`, `1` LangChain warning) |
| **Ruff Lint** | `ruff check backend/app/core/backup_destination.py backend/tests/test_wp54_operational_readiness.py` | **`All checks passed!`** |
| **Docker Compose Validation** | `docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml config --quiet` | **`COMPOSE_EXIT=0`** |
| **Frontend Vitest** | `npm --prefix frontend test -- --run` | **`20/20` files, `96/96` tests passed** (`6.72s`) |
| **Git Diff Hygiene** | `git diff --check -- <4 modified files>` | **Clean (`0` whitespace errors)** |
| **TypeScript / Vite Build / Playwright E2E** | Verified in CI `#141` (`815ec04`) — zero frontend source files modified in WP-54F2 | **`PASS` (CI `#141`: Backend, Frontend, Playwright E2E all `success`)** |
| **PG16 RLS & Integration** | Verified in CI `#141` (`815ec04`) + WP-54A/WP-54E (`19` policies, `0` leaks) | **`PASS`** |

---

## 5. Exact Changed-File Manifest (Local — Uncommitted)

1. `backend/app/core/backup_destination.py`
2. `backend/tests/test_wp54_operational_readiness.py`
3. `infra/docker/nginx.conf`
4. `infra/staging/docker-compose.staging.yml`
5. `docs/operations/WP-54F2_COMPANY_READINESS_AUDIT.md`
6. `CHANGELOG.md`

### Proposed Release Commands (DO NOT EXECUTE WITHOUT AUTHORIZATION)
```powershell
git add -- backend/app/core/backup_destination.py backend/tests/test_wp54_operational_readiness.py infra/docker/nginx.conf infra/staging/docker-compose.staging.yml docs/operations/WP-54F2_COMPANY_READINESS_AUDIT.md CHANGELOG.md
git commit -m "fix(ops): mount staging backups read-only and proxy /redoc"
git push origin main
docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend frontend
```

---

## 6. Outstanding Blockers & Recommended Final Package

- **P0:** None found in application code.
- **P1 (for full live-finance/production operation):** External accounting authorization before enabling GL postings; real SMTP provider configuration for email alerts; cloud KMS + offsite immutable WORM backup storage.
- **P2 (operational hardening):** Deploy WP-54F2 (`backups:ro` mount + Nginx `/redoc` `404`), centralized SIEM/log aggregation, WAF/HTTPS termination, >100k-row load testing, and upgrade GitHub Actions from Node 20 actions (`checkout@v4`, `setup-python@v5`).
- **Recommended Final Package:** **WP-54G — Deploy WP-54F2 to Staging + Confirm `local_status=HEALTHY` & `3001/redoc=404`**, followed by external infra provisioning (SMTP, cloud KMS, offsite WORM).
