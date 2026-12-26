# WP-44 — HR, Employee Management, Leave, Attendance & Payroll Implementation Report

**Date:** 2026-12-25  
**Status:** PASS (local implementation & verification complete; NOT committed, pushed, migrated to staging, or deployed)  
**Alembic head:** `050_hr_and_payroll` (revises `049_multi_warehouse_inventory`)

## 1. Architecture & Reuse

No prior HR, employee, department, leave, attendance, or payroll ORM models existed in NEXUS. WP-44 adds a universal, multi-tenant HR & payroll core reusing:
- `Organization`, `Business`, `UserIdentity` (optional nullable `user_id` FK — platform login is NOT required for every employee).
- `MakerCheckerService.assert_can_approve` & `record_financial_audit_event` (separation of duties on contract approval, leave approval, attendance corrections, and payroll approval; audit summaries strictly omit salaries, national IDs, and emergency contact phone numbers).
- `settings.DATA_DIR` + `app.security.sanitize_filename` (tenant-scoped SHA-256 document store for employee/contract/leave attachments).
- `gateway._sanitize_csv_cell` (formula-injection safe employee directory CSV export + `HR_EXPORT` audit).
- `require_finance_read`, `require_finance_operator`, `require_finance_approver`, `require_finance_owner` plus server-side self-service and privacy checks.
- `downloadProtectedFile`, `getActiveBusinessId`, and `getFinanceOverviewCapabilities` in the frontend.

## 2. Files Added & Modified

### Added
- `backend/app/models/hr.py` (20 tenant-scoped `hr_*` ORM tables)
- `backend/alembic/versions/050_hr_and_payroll.py`
- `backend/app/schemas/hr.py`
- `backend/app/services/hr_service.py`
- `backend/app/api/v1/endpoints/hr.py`
- `backend/tests/test_wp44_hr_payroll.py`
- `frontend/src/services/hr.ts`
- `frontend/src/pages/HrPayrollPage.tsx`
- `frontend/src/utils/wp44.test.ts`
- `docs/operations/WP-44_HR_PAYROLL_IMPLEMENTATION.md`

### Modified
- `backend/app/models/__init__.py` (exported 20 HR models)
- `backend/app/api/v1/api.py` (mounted `/api/v1/hr`)
- `backend/app/api/v1/endpoints/bi.py` (added `GET /api/v1/bi/{business_id}/hr`)
- `backend/tests/test_r0_finance_authorization_and_identity.py` (`bi.router` count `7 -> 8`, `total_routes` `188 -> 189`)
- `frontend/src/App.tsx` (lazy `/hr` route) & `frontend/src/components/layout/Sidebar.tsx` (`HR & Payroll` link)
- `CHANGELOG.md`

## 3. Security, Privacy & Finance Boundaries

- **Directory projection:** `GET /api/v1/hr/{business_id}/employees` and `employees/export` strictly exclude salary, personal email/phone, address, emergency contacts, and national IDs.
- **Sensitive PII:** `GET /api/v1/hr/{business_id}/employees/{id}/sensitive` and restricted HR document downloads require `owner`/`admin` OR owning self-service user (`emp.user_id == ctx.user.id`); others receive HTTP `403`.
- **Compensation & Contracts:** Restricted strictly to `owner`/`admin` (`member`/`viewer`/managers without HR role receive HTTP `403`). Full immutable `hr_contract_versions` history preserved across amendments.
- **Payslips:** `GET /api/v1/hr/{business_id}/payslips/{id}` enforces `owner`/`admin` OR owning employee (`emp.user_id == ctx.user.id`); accessing another employee's payslip returns HTTP `403`.
- **Zero hardcoded country legal rules:** Leave entitlements, accrual methods, carry-forward limits, holiday calendars, and payroll components/rules are fully tenant-configurable.
- **Payroll safety invariants:** Deterministic `Decimal` math (`daily_rate = base_salary / 30`, `hourly_rate = base_salary / (weekly_hours * 52 / 12)`) + SHA-256 `input_snapshot_hash`. Duplicate active runs for the same `(period, scope)` return HTTP `409`; adjustments require `is_adjustment=true` and preserve prior runs as `SUPERSEDED`. `gl_posted=False` and `payment_executed=False` always. External payment evidence requires `owner` role + `APPROVED` status. `finance-summary` outputs read-only department/cost-center allocations and an unposted balanced draft journal preview (`posted=false`).

## 4. Verification Evidence

- **Ruff (6 new WP-44 Python files):** `All checks passed!`
- **Backend pytest:** `25/25` passed in `42.74s` (`test_wp44`, `test_wp43`, `test_wp42`, `test_wp41`, `test_wp40`, `test_wp38h`, `test_r0`).
- **Disposable PostgreSQL 16 (`pgvector/pgvector:pg16`, port `15452`, container removed):**
  - `ALEMBIC_SINGLE_HEAD=050_hr_and_payroll (head)`
  - `PG16_HR_TABLES=20 INDEXES=81 CHECKS=18`
  - `PG16_NEGATIVE_SALARY_CHECK=PASS`
  - `PG16_DOWNGRADE_REUPGRADE=PASS` (`049 -> 050 -> 049 -> 050`)
- **OpenAPI:** `497` paths valid (up from `454`).
- **Frontend Vitest:** `15/15` test files, `78/78` tests passed.
- **Frontend build (`tsc && vite build`):** Passed (`HrPayrollPage` `34.55 kB`).
- **Privacy checks verified in `test_wp44`:** zero salary/national ID/emergency phone leaks in directory, BI, or audit `change_summary`; CSV formula cell escaped (`'=Ali Alpha`); `0` `JournalEntry` rows.

## 5. Known Limitations & Boundaries

- UI forms in `HrPayrollPage.tsx` cover core CRUD/lifecycle flows (teams, positions, work schedules, holiday calendars, payroll components, attendance corrections, and HR document upload/download are live via REST APIs and tested in backend, with compact UI tables reserved for future polish).
- No background notification dispatch (e.g., email/Slack on leave approval) was wired beyond immutable audit events because external SMTP/scheduler remain disabled locally.
- Leave deduction in payroll uses `requested_days` for overlapping approved unpaid leave requests (does not yet prorate multi-period leave spanning two calendar months).
- Zero commits, pushes, staging/production migrations, deployments, payroll payments, bank transactions, GL postings, or scheduler/LLM activations occurred. Pilot accounting activation remains `NO-GO` pending external `WP24-01..03`.
