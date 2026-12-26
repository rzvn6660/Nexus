# WP-47 — Universal Approval Engine, Business Workflows & Governed Automation

## Status
**LOCAL IMPLEMENTATION COMPLETE & VERIFIED** (no Git commit/push, no staging or production migration, no deployment, no real GL postings or payments, no accounting activation, no external LLM or scheduler activation).

## Baseline Verified & Preserved
- Branch: `main`
- Starting commit: `18de4b541e94717f4bc0e2d5a63dcd40ffbf3af5`
- Prior local Alembic chain preserved: `046` → `047` → `048` → `049` → `050` → `051` → `052_bi_saved_reports`
- Ending single Alembic head: `053_universal_approval_engine` (`down_revision = "052_bi_saved_reports"`)
- Existing `MakerCheckerService` (`backend/app/services/finance/maker_checker_service.py`) and append-only SHA-256 hash-chained `finance_audit_events` preserved and reused directly.
- Real `NEXUS Internal Pilot` accounting activation remains **`NO-GO`** pending external `WP24-01..03`.

## Architecture & Database (`053_universal_approval_engine`)
9 tenant-scoped `apv_*` tables (`52` indexes verified on PostgreSQL 16):
- `apv_workflows` — tenant workflow headers (`module`, `entity_type`, `transaction_type`, unique `(business_id, code)`).
- `apv_workflow_versions` — historically inspectable versioned policies (`effective_from`/`to`, `min_amount`/`max_amount`, `currency`, `department_scope`, `sod_policy`, `require_evidence`, `allow_self_approval_sole_prop`, `allow_withdrawal`, `allow_return_for_correction`, `allow_cancellation`, `escalation_hours`).
- `apv_workflow_stages` — ordered `SEQUENTIAL` / `PARALLEL` approval stages (`required_approvals >= 1`, role & user allowlists, per-stage amount bands, SLA hours, escalation targets, evidence/comment rules).
- `apv_instances` — runtime workflow instances (`transaction_version`, canonical SHA-256 `snapshot_hash`, `snapshot_json`, `submitted_by`, `requester_id`, `preparer_id`, `last_editor_id`, `bank_editor_id`, `gl_posted=False`, `payment_executed=False`).
- `apv_instance_stages` — materialized runtime stages tracking `approved_count`, `assigned_to_user_id`, SLA `due_at`, and `escalated_at`.
- `apv_decisions` — **strictly append-only** decision history with SQLAlchemy `before_update`/`before_delete` immutability listeners (`ApprovalDecisionImmutabilityError`) and unique `(business_id, idempotency_key)`.
- `apv_delegations` — time-bound delegation grants with check constraints (`delegator <> delegate`, `ends_at > starts_at`) and DFS cycle detection.
- `apv_evidence_refs` — supporting evidence references with optional `restricted_role` access enforcement.
- `apv_notification_events` — honest internal event log (`channel='INTERNAL_EVENT'`, `delivery_status='RECORDED_NOT_DISPATCHED'`; no external email/scheduler claim).

## Segregation of Duties, Versioning & Concurrency
- Integrates with `MakerCheckerService` (`STRICT_DUAL_CONTROL`, `CREATOR_NE_APPROVER`, `REQUESTER_NE_APPROVER`, `PREPARER_NE_FINAL`, `EDITOR_NE_APPROVER`).
- Always blocks `bank_editor_id` from approving payment-sensitive records (`PAYMENT_AUTHORIZATION`, `VENDOR_BILL`, `SUPPLIER_PAYMENT`, `PAYROLL_RUN`).
- Sole-proprietor disclosure only when `allow_self_approval_sole_prop=True` AND `MakerCheckerService.count_active_admins == 1` (`is_self_approved=True` + audit event).
- PostgreSQL `SELECT ... FOR UPDATE` row locking on `apv_instances` & `apv_instance_stages` plus early `idempotency_key` replay guard (`409`), `expected_transaction_version` & `expected_snapshot_hash` optimistic checks (`409`), and duplicate-vote blocking per stage/version (`409`).
- `record_material_change` bumps `transaction_version`, recomputes canonical SHA-256 `snapshot_hash`, invalidates prior approvals to `RETURNED`, and appends `INVALIDATE_STALE` + `APPROVAL_INVALIDATE` audit events.

## Supported Modules & Bridge (`approval_module_bridge.py`)
24 entity catalog bindings spanning **6 modules** (`FINANCE`, `PROCUREMENT`, `INVENTORY`, `HR`, `PROJECTS`, `CRM`), including real ORM snapshot extraction for `PurchaseRequest`, `PurchaseOrder`, `VendorBill`, `LoanFacility`, `EquityTransaction`, `CrmContract`, `StockCount`, `StockTransfer`, `LeaveRequest`, `AttendanceCorrection`, `PayrollRun`, `Project`, `ProjectBudgetRevision`, and `TimesheetEntry`. Zero automatic GL postings or external payments.

## API Endpoints (`/api/v1/approvals` + BI)
26 unique OpenAPI paths under `/api/v1/approvals/{business_id}/...` (`567` total OpenAPI paths) covering catalog, BI summary, inbox, instance submission (direct or `use_source_record=True`), detail, approve/reject/return/resubmit/withdraw/cancel/reassign/escalate/material-change, restricted evidence upload/read, workflow CRUD/versions/publish/toggle/preview, delegations CRUD, internal notification events, and manual overdue escalation sweep (`POST /escalate-overdue`).
Added `GET /api/v1/bi/{business_id}/approvals` (`bi.router=19`, `total_routes=200` in R0 check) and surfaced approval summary inside `GET /api/v1/bi/{business_id}/executive` while preserving all **20** existing `CROSS_MODULE_METRICS` definitions unchanged.

## WP-46 Gap Review Closures
1. **Domain sub-tab UI polish ([ExecutiveBiPage.tsx](file:///c:/Users/rizvi/nexus/frontend/src/pages/ExecutiveBiPage.tsx)):** Replaced all 6 raw `<pre>{JSON.stringify(...)}</pre>` blocks (`Finance & Capital` capital structure, `Commercial`, `Procurement`, `Inventory`, `HR & Payroll`, `Projects`) with structured enterprise tables and currency-separated panels.
2. **SQL-layer drill-down pagination ([cross_module_bi_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/bi/cross_module_bi_service.py)):** Moved `get_drilldown` pagination (`LIMIT`/`OFFSET` + SQL `COUNT(*)`) and `currency`/`status` filters directly into SQL queries.
3. **Large result set & export consistency test:** Seeded **55** invoices (`44` AED / `11` USD) in [test_wp47_universal_approvals.py](file:///c:/Users/rizvi/nexus/backend/tests/test_wp47_universal_approvals.py); verified disjoint pages (`20` + `20`, `total=44`) and exact CSV export line count (`45` lines = header + `44` AED rows).
4. **Permissions & catalog preservation:** Existing `20` metric definitions untouched; payroll masking and `403` guards verified intact.

## Frontend Workspace (`/approvals`)
- [approvals.ts](file:///c:/Users/rizvi/nexus/frontend/src/services/approvals.ts): Typed API client + pure helpers (`canAdminWorkflows`, `isApprovalOverdue`, `formatApprovalAmount`, `shortHash`).
- [ApprovalsPage.tsx](file:///c:/Users/rizvi/nexus/frontend/src/pages/ApprovalsPage.tsx): Lazy-loaded enterprise workspace (`rounded-lg`, `tabular-nums`, zero gradients/glows/fake metrics) with KPI strip, 6 inbox tabs (`My Pending`, `Submitted by Me`, `Delegated`, `Overdue`, `Completed`, `Rejected / Returned`), `Submit`, `Workflows` (create/publish/toggle/preview), `Delegations`, `Events` (`RECORDED_NOT_DISPATCHED`), and decision detail drawer showing snapshot hash, version, SoD policy, stages, immutable decisions, evidence, and action buttons.
- Wired lazy `/approvals` route in [App.tsx](file:///c:/Users/rizvi/nexus/frontend/src/App.tsx) and `Approvals` link in [Sidebar.tsx](file:///c:/Users/rizvi/nexus/frontend/src/components/layout/Sidebar.tsx).

## Verification Results
- **Ruff lint** (all 8 WP-47 & modified WP-46 Python files): `All checks passed!` (caught & fixed missing `ApprovalInstanceStatus` import and narrowed blind `except Exception` catches to explicit domain exceptions).
- **Backend pytest:**
  - [test_wp47_universal_approvals.py](file:///c:/Users/rizvi/nexus/backend/tests/test_wp47_universal_approvals.py): `1 passed` (`13.15s`) — full 15-step workflow, real PR/PayrollRun bridge, SoD, bank-detail editor block, stage-skip block, idempotency replay `409`, material-change invalidation (`v1→v2→v3`), stale version `409`, restricted evidence `403`, `ApprovalDecision` immutability, delegation & DFS cycle block, overdue manual sweep, reject/cancel exclusion from completed BI count, cross-tenant `403`, honest `RECORDED_NOT_DISPATCHED` events, 55-invoice SQL pagination & CSV export consistency, audit chain, and zero `JournalEntry` rows.
  - Prior regression suite (`test_wp46`..`test_wp40`, `test_wp38h`, `test_r0_finance_authorization_and_identity`): `27 passed` (`bi.router=19`, `total_routes=200`). Combined: **28/28 passed**.
- **Frontend Vitest** (incl. [wp47.test.ts](file:///c:/Users/rizvi/nexus/frontend/src/utils/wp47.test.ts)): **18/18 files, 88/88 tests passed**.
- **TypeScript & Vite production build:** **0 errors** (`ApprovalsPage-BT5w4D68.js` `33.35 kB` / `7.37 kB` gzip; `ExecutiveBiPage-CVnLrGk-.js` `41.32 kB` / `8.15 kB` gzip).
- **Disposable PostgreSQL 16 migration & race drill** (`pgvector/pgvector:pg16`, port `15455`, removed on exit): **`PASS`** — single head `053_universal_approval_engine`, `9` `apv_*` tables, `52` indexes, concurrent twin-thread approval race `['CONFLICT', 'OK']`, `downgrade 052` dropped tables cleanly, `re-upgrade 053` OK, OpenAPI `567` paths (`26` approval paths).
- **Hygiene & Staging:** `git diff --check` clean (LF/CRLF warnings on pre-existing files only); `6/6` staging containers healthy and untouched; zero temp WP-47 containers remaining.

## Files Created / Modified
- Created: `backend/app/models/approvals.py`, `backend/app/schemas/approvals.py`, `backend/alembic/versions/053_universal_approval_engine.py`, `backend/app/services/approval_engine_service.py`, `backend/app/services/approval_module_bridge.py`, `backend/app/api/v1/endpoints/approvals.py`, `backend/tests/test_wp47_universal_approvals.py`, `frontend/src/services/approvals.ts`, `frontend/src/pages/ApprovalsPage.tsx`, `frontend/src/utils/wp47.test.ts`, `docs/operations/WP-47_UNIVERSAL_APPROVAL_ENGINE.md`.
- Modified: `backend/app/models/__init__.py`, `backend/app/api/v1/api.py`, `backend/app/api/v1/endpoints/bi.py`, `backend/app/services/bi/cross_module_bi_service.py`, `backend/tests/test_r0_finance_authorization_and_identity.py`, `frontend/src/services/executiveBi.ts`, `frontend/src/pages/ExecutiveBiPage.tsx`, `frontend/src/App.tsx`, `frontend/src/components/layout/Sidebar.tsx`, `CHANGELOG.md`.

## Known Limitations & Risks
- Existing module endpoints (WP-40..45) still keep their direct `MakerCheckerService` calls for backward compatibility; they submit into the Universal Approval Engine via `use_source_record=True` (`approval_module_bridge.py`) without duplicating or breaking legacy routes.
- Internal notification events are strictly recorded (`RECORDED_NOT_DISPATCHED`); external email dispatch and scheduled overdue sweeps remain disabled.
- `list_inbox` filters `my_pending`/`delegated` authority in Python after tenant/status SQL filtering (fine for typical inbox sizes; move role/JSON predicates into SQL if tenant queues exceed tens of thousands of pending items).
- `Workflow Admin` UI form currently configures single-stage policies directly; multi-stage versions are supported via API (`POST /workflows`, `POST /workflows/{id}/versions`).
- Live browser visual inspection of `/approvals` and polished `/intelligence` was not run against staging (staging untouched).
