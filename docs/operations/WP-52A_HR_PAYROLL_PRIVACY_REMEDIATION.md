# WP-52A — Critical HR Payroll Privacy Remediation (P1)

**Date:** `2026-12-27`  
**Severity:** **P1 Security / Privacy Defect**  
**Base Commit:** `a8ecd9b9e545cf4f34cb066409c11116bd5d7577` (`main == origin/main`)  
**Alembic Head:** `055_inventory_cost_semantics_and_indexes` (**zero schema changes / zero migrations**)  
**Safety Confirmation:** **Implemented and verified locally ONLY. NO commit, NO push, NO staging deployment, NO production touch, NO accounting/GL/payment/scheduler/LLM/paid-service activation. WP-53 NOT started.**

---

## 1. Root Cause & Complete Exposure Audit

During live WP-52 staging acceptance, querying `GET /api/v1/bi/{business_id}/hr` as a `viewer` (after a calculated `PayrollRun` existed) exposed:
- `payroll_by_period` (incl. `employee_count`, `run_number`, `total_gross`, `total_net`, `total_employer_cost`)
- `payroll_by_department` (incl. `department`, `currency`, `total_gross`)

**Codebase-wide audit discovered TWO affected endpoints** (both calling `HrService.get_bi_summary(...)` without passing `actor_role`):
1. `GET /api/v1/bi/{business_id}/hr` — [bi.py:153-169](file:///c:/Users/rizvi/nexus/backend/app/api/v1/endpoints/bi.py#L153-L169)
2. `GET /api/v1/hr/{business_id}/bi/summary` — [hr.py:154-166](file:///c:/Users/rizvi/nexus/backend/app/api/v1/endpoints/hr.py#L154-L166)

**Other audited HR endpoints (already protected):**
- `GET /api/v1/hr/{business_id}/employees/export` & `/employees`: exclude salary, PII, emergency contact.
- `GET /api/v1/hr/{business_id}/employees/{employee_id}/sensitive`: enforces `owner`/`admin` or self (`403`).
- `GET /api/v1/hr/{business_id}/payslips/{payslip_id}`: enforces `owner`/`admin` or self (`403`).
- `/api/v1/hr/{business_id}/payroll/*`: enforces `require_finance_operator` (`owner`/`admin` only).
- `CrossModuleBIService` (`/executive`, drilldowns, CSV exports): already enforced `_is_hr_role(actor_role)`.

---

## 2. Fix Implemented (Server-Side, Fail-Closed, Zero Duplication)

- Added shared `HrService.is_payroll_privileged_role(role: str | None) -> bool` returning `True` **only** for `owner` and `admin` (fails closed for `viewer`, `member`, `compliance_officer`, `""`, and `None`).
- Reused `HrService.is_payroll_privileged_role` in `CrossModuleBIService._is_hr_role` (single source of truth).
- Updated `HrService.get_bi_summary(..., actor_role: str | None = None)` in [hr_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/hr_service.py#L1352-L1441): when unauthorized, **skips querying `PayrollRun`/`PayrollPeriod`/`Payslip` altogether** and returns `payroll_by_period=[]`, `payroll_by_department=[]`, `payroll_restricted=True`, while keeping non-sensitive aggregate metrics (`headcount_total`, `headcount_by_status`, `headcount_by_department`, `new_hires_ytd`, `terminations_ytd`, leave & attendance totals) intact.
- Added `payroll_restricted: bool = False` to `HrBiSummaryOut` in [hr.py](file:///c:/Users/rizvi/nexus/backend/app/schemas/hr.py#L334-L337).
- Passed `actor_role=auth_ctx.role` from [bi.py:164](file:///c:/Users/rizvi/nexus/backend/app/api/v1/endpoints/bi.py#L164), `actor_role=ctx.role` from [hr.py:161](file:///c:/Users/rizvi/nexus/backend/app/api/v1/endpoints/hr.py#L161), and `actor_role=actor_role` from [cross_module_bi_service.py:244](file:///c:/Users/rizvi/nexus/backend/app/services/bi/cross_module_bi_service.py#L244).
- Updated [hr.ts](file:///c:/Users/rizvi/nexus/frontend/src/services/hr.ts#L146-L149) (`payroll_restricted?: boolean`) and [HrPayrollPage.tsx](file:///c:/Users/rizvi/nexus/frontend/src/pages/HrPayrollPage.tsx#L182) to display `"Restricted: aggregated payroll figures require Owner or Admin role."` instead of a blank box when masked.

---

## 3. Role-by-Role & Security Test Matrix (`test_wp52a_hr_payroll_privacy.py`)

Verified against the **actual serialized HTTP JSON responses** of `/api/v1/bi/{b}/hr`, `/api/v1/hr/{b}/bi/summary`, and `/api/v1/bi/{b}/executive`:

| Role / Case | Empty Payroll | Live `PayrollRun` (`12000.0000`) | Result |
| --- | --- | --- | --- |
| `owner` | `200`, `payroll_restricted=False`, `[]` | `200`, `payroll_restricted=False`, period & dept totals visible (`gl_posted=False`, `payment_executed=False`) | **PASS** |
| `admin` | `200`, `payroll_restricted=False`, `[]` | `200`, `payroll_restricted=False`, period & dept totals visible | **PASS** |
| `viewer` | `200`, `payroll_restricted=True`, `[]` | `200`, `payroll_restricted=True`, `[]`, zero forbidden tokens (`12000`, `RUN-52A-1`, `total_gross`, `total_net`, `total_employer_cost`); headcount intact | **PASS** |
| `member` | `200`, `payroll_restricted=True`, `[]` | `200`, `payroll_restricted=True`, `[]`, zero forbidden tokens | **PASS** |
| `compliance_officer` | `200`, `payroll_restricted=True`, `[]` | `200`, `payroll_restricted=True`, `[]`, zero forbidden tokens | **PASS** |
| `actor_role=None` / `""` (direct service) | — | Fails closed (`payroll_restricted=True`, `[]`) | **PASS** |
| Cross-tenant (`org_b` owner → `biz_a`) | — | `403`/`404`, zero payroll leakage in error body | **PASS** |
| Missing auth / invalid JWT | — | `401`/`403`, zero payroll leakage in error body | **PASS** |
| `JournalEntry` rows created | `0` | `0` | **PASS** |

---

## 4. Verification Results

- **Backend pytest (`11` files):** **`66 passed, 0 failed, 8 warnings in 30.68s`** (`test_wp52a_hr_payroll_privacy.py` `2/2`, `test_wp44_hr_payroll.py` `1/1`, `test_wp46_cross_module_bi.py` `1/1`, `test_wp48_security_saas_dr.py` `2/2`, `test_wp50` `5/5`, `test_wp50r` `4/4`, `test_wp50s` `2/2`, `test_wp51` `3/3`, `test_sec01` `4/4`, `test_sec02` `19/19`, `test_auth_security` `23/23`).
- **Disposable PostgreSQL 16 (`scratch/wp52a_pg16_verify.py` @ `055`):** **`WP52A_PG16_HR_MASKING_VERIFIED`** (real `PayrollRun` + `Payslip`, all role cases + `JournalEntry == []`, container auto-removed).
- **Frontend Vitest (`npm --prefix frontend test`):** **`20/20` files, `96/96` tests passed (`13.34s`)**.
- **TypeScript + Build:** **`tsc --noEmit` exit `0`**, **`vite build` `6.88s`** (`index-DjzcCGZ3.js 143.05 kB`, `HrPayrollPage-BJ0TQRRD.js 32.73 kB`, `0` warnings).
- **Ruff (`--select F,W293`, all `6` changed Python files):** **`All checks passed!` (`0` errors)**.
- **Whitespace:** `git diff --check` exit `0`.

---

## 5. Changed-File Inventory (Local Uncommitted — `107` Unrelated Untracked Preserved)

**Modified tracked (`8`):**
- `backend/app/schemas/hr.py`
- `backend/app/services/hr_service.py`
- `backend/app/api/v1/endpoints/bi.py`
- `backend/app/api/v1/endpoints/hr.py`
- `backend/app/services/bi/cross_module_bi_service.py`
- `frontend/src/services/hr.ts`
- `frontend/src/pages/HrPayrollPage.tsx`
- `CHANGELOG.md`

**New untracked (`3` — `2` WP-52A + `1` WP-52 report; `110` total incl. `107` unrelated):**
- `backend/tests/test_wp52a_hr_payroll_privacy.py`
- `docs/operations/WP-52A_HR_PAYROLL_PRIVACY_REMEDIATION.md` *(this report)*
- `docs/operations/WP-52_CONTROLLED_STAGING_RELEASE.md` *(created in WP-52, updated w/ remediation reference)*

*(Note: `WP-51_UNIVERSAL_WORKFLOW_RELIABILITY.md` did not require editing since WP-52A remediates a pre-existing WP-44/WP-46 HR BI gap uncovered during WP-52 staging acceptance.)*

---

## 6. Remaining Risks & Staging Deployment Prerequisites

- **Staging is STILL running commit `a8ecd9b`** (still vulnerable on `/api/v1/bi/{b}/hr` and `/api/v1/hr/{b}/bi/summary` until this patch is authorized, committed, pushed, and deployed!).
- **Verdict:** **Local WP-52A Remediation `GO` (fixed & verified locally)** | **Staging Acceptance remains `NO-GO`** until separately authorized to commit, push, rebuild/redeploy staging `backend` + `frontend`, and re-run `D_HR_PAYROLL` live check (zero DB migration required).
- **External infra blockers unchanged:** `EMAIL_NOT_CONFIGURED`, no offsite WORM/KMS/RLS; Accounting/Production/Public SaaS remain `NO-GO`.
