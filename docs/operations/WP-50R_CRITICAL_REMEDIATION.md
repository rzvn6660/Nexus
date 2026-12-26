# WP-50R — Critical Remediation and Re-Acceptance Report

**Date:** `2026-12-26`  
**Branch:** `main`  
**Base Commit:** `18de4b541e94717f4bc0e2d5a63dcd40ffbf3af5`  
**Alembic Head:** `055_inventory_cost_semantics_and_indexes (head)` — single linear head, **no new migration created in WP-50R**  
**Scope:** Remediation of every P1 finding from [WP-50_FINAL_INDEPENDENT_VERIFICATION.md](file:///c:/Users/rizvi/nexus/docs/operations/WP-50_FINAL_INDEPENDENT_VERIFICATION.md), full 8-journey end-to-end tests, unique test-count correction, and re-acceptance. **WP-51 was NOT started.**

---

## 1. P1 Findings & Resolutions

### P1-1 — Bidirectional Atomic Approval State Consistency (RESOLVED)
- **Root cause:** WP-50A routed positive module approvals through `authorize_and_record_module_approval`, but negative module actions (`reject`, `return`, `cancel`) did not sync to open `PENDING` `ApprovalInstance` rows, direct `/api/v1/approvals/{biz}/instances/{id}/{approve|reject|return|cancel}` calls did not write back to source business records or subledgers, and auto-submit reused the approver's `actor_role` instead of looking up the creator's membership role.
- **Fixes implemented:**
  - `backend/app/services/approval_module_bridge.py`:
    - Fixed auto-submit role attribution to look up `OrganizationMembership.role` for `record_created_by` (fallback `"member"`, never the approver's role).
    - Passed `skip_source_sync=True` when module callers invoke `ApprovalEngineService.approve_instance` to prevent recursive write-back.
    - Added `sync_module_negative_decision(...)` to propagate module-initiated `reject`, `return`, and `cancel` decisions atomically to any open `PENDING` `ApprovalInstance` (`skip_source_sync=True`).
    - Added `apply_universal_decision_to_source_record(...)` to write back terminal/negative universal decisions across all 15 WP-40–45 entity types (`PURCHASE_REQUEST`, `PURCHASE_ORDER`, `LOAN_REQUEST`, `LOAN_DISBURSEMENT`, `EQUITY_TRANSACTION`, `CONTRACT_EXCEPTION`, `STOCK_TRANSFER`, `STOCK_ADJUSTMENT`, `LEAVE_REQUEST`, `ATTENDANCE_CORRECTION`, `EMPLOYEE_CHANGE`, `PAYROLL_RUN`, `PROJECT_ACTIVATION`, `PROJECT_BUDGET`, `TIMESHEET`) using `_from_universal_engine=True` and `_universal_is_self_approved`, executing real subledger effects while keeping `post_to_gl=False` and `payment_executed=False`. *(Note corrected in WP-50S: previously miscounted as 14; `EMPLOYEE_CHANGE` extractor and direct negative write-back tests for `EMPLOYEE_CHANGE`, `PROJECT_ACTIVATION`, and `PROJECT_BUDGET` were completed in WP-50S.)*
    - Fixed latent `EquityTransaction` bug in `extract_source_record` (`transaction_ref` / `transaction_type` → `reference` / `tx_type` / `share_count`).
    - Mapped domain exceptions (`PermissionError`/`MakerCheckerViolationError`, `LookupError`, `RuntimeError`, `ValueError`) into `ApprovalForbiddenError`/`ApprovalNotFoundError`/`ApprovalConflictError`/`ApprovalError` so HTTP callers cleanly roll back and return `403`/`404`/`409`/`400`.
  - `backend/app/services/approval_engine_service.py`: Added `skip_source_sync: bool = False` to `approve_instance`, `reject_instance`, `return_for_correction`, and `cancel_instance` (plus `db.flush()` before sync in `cancel_instance`), invoking `apply_universal_decision_to_source_record` inside the same DB transaction.
  - All 6 WP-40–45 services (`loans_and_equity_service.py`, `crm_service.py`, `procurement_service.py`, `inventory_ops_service.py`, `hr_service.py`, `projects_service.py`): Added `_from_universal_engine` / `_universal_is_self_approved` guards and `sync_module_negative_decision` calls on negative transitions.
  - Fixed latent return-type bug in `procurement_service.py:po_action` returning raw ORM `po` instead of `cls.serialize_po(db, po)` on partial multi-stage PO approvals.
- **Evidence (`test_p1_1_bidirectional_approval_sync_and_rollback` + PG16 `PG16_APV_RACE`):**
  - Auto-submit records `u_member` with role `"member"` (not approver's `"owner"`).
  - PR `reject`/`return`/`cancel` syncs both `PurchaseRequest` and `ApprovalInstance`.
  - Direct `/approvals` approve/reject/return/cancel writes back across PR, PO, CRM Contract, LoanFacility/LoanTransaction, EquityTransaction, StockTransfer, StockCount, LeaveRequest (releases `pending_days`), AttendanceCorrection (restores `PRESENT`), and PayrollRun (returns to `CALCULATED`, `gl_posted=False`, `payment_executed=False`). *(Direct negative write-back tests for `EMPLOYEE_CHANGE`, `PROJECT_ACTIVATION`, and `PROJECT_BUDGET` were added in WP-50S — see `WP-50S_COST_INTEGRITY_CLOSURE.md`.)*
  - Approval-time `LoansEquityError` on over-disbursement rolls back **both** `ApprovalInstance` (`PENDING`) and `LoanTransaction` (`SUBMITTED`), leaving `outstanding_principal` unchanged at `8000.0000`.
  - Cross-tenant `403`, SoD self-approval `403`, stale `snapshot_hash` `409`, idempotency replay `409`.
  - Real PostgreSQL 16 concurrent `approve_instance` race: `['CONFLICT', 'OK']`, `pr_status=APPROVED`, `inst_status=APPROVED`.

### P1-2 — Notification Savepoint Transaction Safety (RESOLVED)
- **Root cause:** `NotificationService.enqueue` called `db.rollback()` inside `except IntegrityError:`, which aborted unrelated caller mutations in the same outer transaction (such as approval decisions).
- **Fix implemented (`backend/app/services/notification_service.py`):**
  - Wrapped `db.add(row); db.flush()` inside `with db.begin_nested():` (savepoint) in `enqueue`; re-raises if `IntegrityError` was not caused by an existing `(business_id, dedup_key)` row.
  - Wrapped `NotificationInboxItem` insert inside `with db.begin_nested():` in `_deliver_single_row` to survive concurrent inbox uniqueness collisions cleanly.
- **Evidence:**
  - SQLite (`test_p1_2_notification_savepoint_and_outer_tx_safety`): Simulated `IntegrityError` race preserves outer caller `Product` mutation (`NTF-OUTER-OK` committed), returns `(existing, False)`, keeps `1` inbox row, and outer `db.rollback()` reverts both `NTF-OUTER-RB` and `rollback-dedup-50r`.
  - Disposable PostgreSQL 16 (`PG16_NTF_RACE`): Two concurrent threads each write an outer `Product` row and call `enqueue` with the same `dedup_key`; result: `created_flags=[False, True]`, `outer_products_committed=2`, `outbox_rows=1`, `inbox_rows=2` (1 from setup approval submission + 1 from concurrent `dedup_key` winner).

### P1-3 — Inventory Unit Cost Data Integrity (RESOLVED)
- **Root cause:** `DataGatewayService` auto-created `Uncataloged Product` rows with `unit_cost = Decimal("0.00")`; `cost_semantics.py` misclassified those historical ambiguous `0.00` rows as `EXPLICIT_ZERO_COST`; `product/performance.py`, `time_series.py`, and `dimensional.py` still coerced missing costs to `0.00`; and `commercial.py`, `diagnostic.py`, and `kpi_catalogue.py` filtered `unit_cost > 0`, wrongly excluding valid `EXPLICIT_ZERO_COST` products.
- **Historical ambiguous `0.00` policy:** Without rewriting historical database records, `cost_semantics.classify_unit_cost` classifies any `Product` whose name starts with `"Uncataloged Product"` and has `unit_cost == 0` (or `None`) as **`UNKNOWN_COST`**. Genuine named catalog products with `unit_cost == 0.00` remain **`EXPLICIT_ZERO_COST`**, non-stock services with `cost_applicability == "NOT_APPLICABLE"` remain **`NOT_APPLICABLE`**, and positive costs are **`KNOWN_COST`**.
- **Fixes implemented:**
  - `backend/app/analytics/inventory/cost_semantics.py`: Added `UNCALOGED_PRODUCT_PREFIX`, `is_uncataloged_product_name`, and optional `product_name` kwarg on `classify_unit_cost` / `compute_line_valuation`.
  - `backend/app/services/data_gateway_service.py`: Both auto-created `Uncataloged Product` branches now set `unit_cost = None`. Updated `backend/tests/test_analytical_trust_and_certification_hardening.py:218` accordingly.
  - `backend/app/analytics/inventory/stock.py` & `turnover.py`: Pass `product_name`; `stock.py` marks `"unvalued": not data["has_valued"]` on warehouse breakdown metadata and clarifies warning wording.
  - `backend/app/services/inventory_ops_service.py` & `backend/app/api/v1/endpoints/inventory_ops.py`: Pass `product_name` to `classify_unit_cost` in `get_valuation_summary`, `/movements` JSON (`cost_status` added), and `/movements/export` CSV.
  - `backend/app/analytics/core/models.py`: Made `ProductPerformanceItem.{cogs,gross_profit,gross_margin_pct}` and `TimeSeriesPoint.value` nullable with `valuation_complete` / `cost_status` / `unknown_cost_item_count` / `warnings` metadata.
  - `backend/app/analytics/product/performance.py`: Removed `func.coalesce(..., Decimal("0.00"))` in both `get_product_rankings` and `get_category_breakdown`; withholds COGS/profit/margin (`None`) and sorts unvalued items last when cost is `UNKNOWN_COST`.
  - `backend/app/analytics/descriptive/time_series.py`: Tracks `UNKNOWN_COST` items per bucket; retains honest `revenue` total with `valuation_complete=False` + warning + `secondary_value=None`, and withholds `profit` (`None`) instead of fabricating `rev - 0.0`.
  - `backend/app/analytics/continuous/dimensional.py`: Removed `func.coalesce` in category margin query, skipped incomplete categories, and fixed latent ordering bug where zero-revenue periods triggered the `UNKNOWN_COST` message before the zero-revenue guard (caught by `test_continuous_ratio_metric_edge_cases`).
  - `backend/app/analytics/analyst/skills/commercial.py`, `backend/app/analytics/analyst/skills/diagnostic.py`, `backend/app/analytics/pulse/kpi_catalogue.py`: Replaced `unit_cost > 0` / truthy `p.unit_cost` checks with `is not None` / `Product.unit_cost.is_not(None)` while retaining `~Uncataloged Product%` exclusion so valid `EXPLICIT_ZERO_COST` products are included. Updated legacy `test_pulse_missing_cost_data_strictly_unavailable` to use `unit_cost=None` (Migration 027 / WP-50R semantics).

---

## 2. Eight Complete Cross-Module Journeys (`test_wp50r_all_eight_complete_cross_module_journeys`)

All 8 journeys ran end-to-end with intermediate-state assertions, **`JournalEntry == 0`**, **`gl_posted == False`**, and **`payment_executed == False`**: *(Domain `/bi/crm-contracts`, `/bi/projects`, `/bi/inventory`, and `domains.capital.equity_by_currency` assertions were added in WP-50S to close the WP-50R verification caveat.)*

| # | Journey | Result | Key Verified Intermediate State |
| --- | --- | --- | --- |
| 1 | CRM customer → contract → project → timesheet → cost → BI | **PASS** | Contract `APPROVED`/`ACTIVE` → linked `PRJ-J1` → operational labor cost `2000.0000`, `gl_posted=False` |
| 2 | PR → 2-stage approval → PO → GRN → inventory → VendorBill 3-way match → BI | **PASS** | Stage 1 (`admin`) keeps PR `SUBMITTED`; Stage 2 (`owner`) moves PR `APPROVED` → PO issued → GRN syncs `WarehouseStockBalance=10.0000` → DRAFT `VendorBill` linked → 3-way match `MATCHED` |
| 3 | Employee → contract → leave → attendance → payroll → approval → restricted payslip | **PASS** | `LeaveBalance.used_days=2.00`, `owner` sees 1 payslip (`200`), `viewer` blocked (`403`), `gl_posted=False`, `payment_executed=False` |
| 4 | Loan → approval → disbursement → repayment → outstanding balance → BI | **PASS** | `60000 - 15000 = 45000.0000`, reconciled in `domains.capital.debt_by_currency` |
| 5 | Equity issuance → transfer → ownership % → BI | **PASS** | `1000` issued, `250` transferred → `750.0000` / `250.0000` (`75%` / `25%`) |
| 6 | Project → task → allocation → timesheet → actual cost → budget variance | **PASS** | `actual_operational_cost=2000.0000`, `budget_variance=48000.0000`, budget revision updates `budget_amount=55000.0000`, `accounting_posted_cost=0.0000` |
| 7 | Multi-stage approval → source state → hash-chained audit → notification | **PASS** | `FinancialAuditEvent >= 20`, `NotificationInboxItem` created & marked read, unconfigured email row has `status=NOT_CONFIGURED` / `provider_name=EMAIL_NOT_CONFIGURED` |
| 8 | Inventory transfer (create→submit→approve→dispatch→receive) → balances → valuation → BI | **PASS** | `WH-J1=6.0000`, `WH-J2=4.0000`, AED valuation `10000.0000`, `is_gl_posted=False` |

---

## 3. Updated `MakerCheckerService.` Inventory (`backend/app`)

Recounted live via `Get-ChildItem -Path backend\app -Recurse -Filter *.py | Select-String -Pattern 'MakerCheckerService\.'`:

- **Total raw matches:** `36` (`30` executable calls + `6` comments/docstrings) — corrected from WP-50's `31 + 5` typo in [WP-50_RELEASE_BLOCKER_CLOSURE.md](file:///c:/Users/rizvi/nexus/docs/operations/WP-50_RELEASE_BLOCKER_CLOSURE.md).
- **WP-40–45 operational services:** **`0`** direct executable calls remaining.
- **Breakdown of 30 executable calls:**
  - `2` core inside `approval_engine_service.py` (L1065, L1068)
  - `1` bridge fallback inside `approval_module_bridge.py` (L363)
  - `2` `assert_editable_draft` guards (`payables_service.py:657`, `purchases_and_expenses_service.py:350`)
  - `25` core Finance R1/R5/WS1 accounting/GL calls (preserved intentionally while accounting remains `NO-GO`)
- **6 comments/docstrings:** `approval_module_bridge.py:331`, `crm_service.py:6`, `inventory_ops_service.py:11`, `procurement_service.py:9`, `projects_service.py:8`, `loans_and_equity_service.py:6`.

---

## 4. Files Changed in WP-50R

**Backend code modified:**
- `backend/app/services/notification_service.py`
- `backend/app/services/approval_module_bridge.py`
- `backend/app/services/approval_engine_service.py`
- `backend/app/services/finance/loans_and_equity_service.py`
- `backend/app/services/crm_service.py`
- `backend/app/services/procurement_service.py`
- `backend/app/services/inventory_ops_service.py`
- `backend/app/services/hr_service.py`
- `backend/app/services/projects_service.py`
- `backend/app/services/data_gateway_service.py`
- `backend/app/api/v1/endpoints/inventory_ops.py`
- `backend/app/analytics/inventory/cost_semantics.py`
- `backend/app/analytics/inventory/stock.py`
- `backend/app/analytics/inventory/turnover.py`
- `backend/app/analytics/core/models.py`
- `backend/app/analytics/product/performance.py`
- `backend/app/analytics/descriptive/time_series.py`
- `backend/app/analytics/continuous/dimensional.py`
- `backend/app/analytics/analyst/skills/commercial.py`
- `backend/app/analytics/analyst/skills/diagnostic.py`
- `backend/app/analytics/pulse/kpi_catalogue.py`

**Tests added / updated:**
- `backend/tests/test_wp50r_remediation_and_journeys.py` (new — 4 comprehensive suites covering P1-1, P1-2, P1-3, and all 8 journeys)
- `backend/tests/test_analytical_trust_and_certification_hardening.py` (`L218` → `prod.unit_cost is None`)
- `backend/tests/test_pulse_management_intelligence.py` (`unit_cost=None` for missing-cost test)

**Docs updated / created:**
- `docs/operations/WP-50_RELEASE_BLOCKER_CLOSURE.md` (corrected `59/59` → `57/57` and `31 + 5` → `30 + 6`)
- `docs/operations/WP-50R_CRITICAL_REMEDIATION.md` (this report)
- `CHANGELOG.md`

**Disposable scratch test (outside repo, cleaned container):** `wp50r_pg16_check.py` (container `nexus_wp50r_pg16` removed in `finally`).

---

## 5. Exact Commands & Actual Results

| Command | Result |
| --- | --- |
| `backend\.venv\Scripts\python.exe -m pytest -q` (23 unique files: `test_wp50r`, `test_wp50`, `test_wp40..49`, `test_analytics_inventory`, `test_analytical_trust_and_certification_hardening`, `test_analytics_products`, `test_analytics_timeseries`, `test_analytics_acceptance_2`, `test_pulse_management_intelligence`, `test_continuous_intelligence_phase29`, `test_config`, `test_r0_finance_authorization_and_identity`, `test_wp37_account_recovery`, `test_wp38h_invitations_and_export`) | **`134 passed, 0 failed, 1 warning in 36.30s`** (exact unique count, no double-counting) |
| `backend\.venv\Scripts\python.exe <scratch>\wp50r_pg16_check.py` (`pgvector/pgvector:pg16`, auto-removed) | **`PG16_ALL_CHECKS_PASSED`** (`alembic current: 055_inventory_cost_semantics_and_indexes (head)`, `created_flags=[False, True]`, `outer_products_committed=2`, `outbox_rows=1`, `outcomes=['CONFLICT', 'OK']`, `pr_status=APPROVED`, `inst_status=APPROVED`) |
| `backend\.venv\Scripts\ruff.exe check --select F,W293` (22 WP-50R Python files) | **`0` errors in all WP-50R code**; `6` pre-existing untouched errors in `diagnostic.py` (`F401`, 2x `F541`) and `kpi_catalogue.py` (3x `F841`) |
| `npm --prefix frontend test` | **`20/20` files, `96/96` tests passed** (`12.92s`) |
| `npm --prefix frontend run type-check` | **`tsc --noEmit` exit `0`** |
| `npm --prefix frontend run build` | **`0` errors, `2202` modules built in `10.07s`** (advisory: `index-DkePLt5F.js` `1,187.26 kB` / `234.85 kB` gzip > `700 kB`) |
| `Push-Location backend; .\.venv\Scripts\python.exe -m alembic heads; Pop-Location` | `055_inventory_cost_semantics_and_indexes (head)` (single head) |
| `docker ps --format "{{.Names}}\|{{.Status}}"` | `6/6` staging containers healthy & untouched (`nexus_frontend_staging`/`nexus_backend_staging` `Up 34 hours`; postgres/scheduler/mailpit/redis `Up 5 days`) |
| `git diff --check` | Exit `0` (LF/CRLF notices only) |

---

## 6. Remaining P2 / P3 Items & Unresolved Blockers

1. **External email delivery:** Still `EMAIL_NOT_CONFIGURED` until authorized SMTP/provider credentials are configured. Legacy Pulse notification adapters (`email.py`, `telegram.py`, `whatsapp.py`) still retain separate `DeliveryStatus.MOCKED` stubs.
2. **Backup & KMS infrastructure:** Offsite immutable WORM backup storage and external KMS remain unprovisioned (`offsite_verified=False`, `worm_verified=False`, `external_kms_verified=False`).
3. **PostgreSQL RLS:** Not enabled yet (concrete rollout plan documented in WP-50; requires dedicated connection-context rollout and end-to-end verification).
4. **Pre-existing scheduler defaults:** `backend/app/core/config.py:261-262` still defaults `CONTINUOUS_SCHEDULER_ENABLED` / `CONTINUOUS_SCHEDULER_AUTOSTART` to `True` in local config (unchanged per scope; WP-50 notification scheduler remains disabled).
5. **Pre-existing Ruff warnings:** `6` untouched `F401`/`F541`/`F841` findings in `diagnostic.py` and `kpi_catalogue.py` reported only per `AGENTS.md` rule 4.
6. **Pre-existing bundle size & EN/AR inner pages:** Main JS chunk `1,187.26 kB` raw / `234.85 kB` gzip (advisory); inner legacy forms remain English.
7. **External opening-balance evidence:** `WP24-01`, `WP24-02`, and `WP24-03` remain unprovided.
8. **Remaining core Finance `MakerCheckerService` calls (`25`):** Intentionally retained while accounting remains `NO-GO`.
9. **Approval expiry/withdrawal sync:** `expire_overdue_sweep` and `withdraw_instance` mark the universal instance terminal without altering source rows unless explicitly wired in a future pass.
10. **Full backend suite:** `134/134` unique tests executed across 23 relevant files (not all 216 backend test files in the repo).

---

## 7. Separate Readiness Verdicts

| Target | Verdict | Rationale |
| --- | --- | --- |
| **Local development** | **READY** | All 3 P1 defects fixed and proven with `134/134` unique backend tests, PG16 savepoint + concurrency race checks, `96/96` Vitest, `tsc --noEmit`, `vite build`, and single head `055` |
| **Controlled staging** | **CONDITIONAL** | Requires authorized selective commit/push, staging DB backup, and `046 → 055` rollout (staging untouched) |
| **Internal stakeholder pilot** | **CONDITIONAL** | Requires staging deployment, multi-role live browser QA, and SMTP provider decision (`EMAIL_NOT_CONFIGURED`) |
| **Accounting activation** | **NOT READY (`NO-GO`)** | Blocked pending external `WP24-01..03`, Maker/Checker opening-balance approval, and explicit authorization |
| **Production** | **NOT READY** | Requires offsite WORM backup verification, external KMS, PostgreSQL RLS enforcement, CSP enforce, HSTS, Redis fail-closed proof, and external pentest |
| **Public SaaS** | **NOT READY** | Requires billing/subscriptions, full EN/AR inner-page localization, RLS enforcement, and compliance certification |

---

## 8. Safety Confirmation

- **NO commit.**
- **NO push.**
- **NO staging or production migrations executed.** (`6/6` staging containers untouched.)
- **NO deployment.**
- **NO real payments, payroll executions, or GL `JournalEntry` postings created.**
- **NO accounting, scheduler, external LLM, or paid service activated.**
- **WP-51 NOT started.**
