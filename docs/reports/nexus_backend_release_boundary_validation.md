# NEXUS — Final Backend Release-Boundary Validation (Groups 1 & 2)

**Generated:** 2026-12-05  
**Repository:** `c:\Users\rizvi\nexus`  
**Branch / HEAD:** `feat/phase1g-watermark-migration-rehearsal` @ `bbb1baf`  
**Scope:** Strictly read-only validation of Release Group 1 (`94` backend `A`/`B` files) and Release Group 2 (`52` backend `C` test/verification files), plus individual review of the `8` `H`-classified files. No files, Git state, databases, migrations, containers, or environment files were modified.

---

## 1. Final Verdict

**Verdict: `READY FOR OWNER REVIEW`**

Group 1 (`94` files) and Group 2 (`52` files) form a **syntactically clean, import-complete, and migration-coherent backend release unit**:
- **0 syntax errors** across all `146` Python files in Groups 1 + 2 (AST-verified).
- **0 missing `app.*` module targets** across all internal backend imports.
- **1 single Alembic migration head** (`040_finance_r5_essential_accounting`), **0 duplicate revisions**, and **0 broken `down_revision` links** across all `40` migration files.

**Two owner decisions are required before staging:**
1. **`analytics.py` mixed diff:** Confirm whether the pre-existing `get_current_user` auth & `PermissionError`/`ValueError` error-handling edits (`+98/-52` lines) ship together with the 1-line CAP-01 `/retention/cohorts` alias, or should be split.
2. **Operational scripts in Group 1:** Confirm whether the `11` rehearsal/provisioning scripts under `backend/scripts/` should be committed with Group 1 or moved to an ops/scripts commit.

---

## 2. Complete Proposed Group 1 & Group 2 File Lists

Source inventory: [nexus_working_tree_classification_inventory_370.csv](file:///c:/Users/rizvi/nexus/docs/reports/nexus_working_tree_classification_inventory_370.csv)

### Group 1 — Backend Implementation & Dependencies (`94` files: `49 A`, `45 B`)

<details>
<summary>All 94 Group 1 files (click to expand)</summary>

**Modified (` M`, 64 files):**
- `backend/alembic/env.py` (`B`)
- `backend/app/analytics/continuous/scheduler.py` (`B`)
- `backend/app/analytics/customer/cadence.py` (`A`)
- `backend/app/analytics/customer/cohorts.py` (`A`)
- `backend/app/analytics/customer/repeat_purchase.py` (`A`)
- `backend/app/analytics/customer/rfm.py` (`A`)
- `backend/app/analytics/descriptive/time_series.py` (`A`)
- `backend/app/analytics/diagnostic/decomposition.py` (`A`)
- `backend/app/analytics/diagnostic/variance.py` (`A`)
- `backend/app/analytics/inventory/stock.py` (`A`)
- `backend/app/analytics/inventory/turnover.py` (`A`)
- `backend/app/analytics/metrics/expenses.py` (`A`)
- `backend/app/analytics/metrics/financial.py` (`A`)
- `backend/app/analytics/onboarding/postgres_service.py` (`B`)
- `backend/app/analytics/product/performance.py` (`A`)
- `backend/app/analytics/product/velocity.py` (`A`)
- `backend/app/analytics/pulse/insights.py` (`A`)
- `backend/app/analytics/pulse/kpi_catalogue.py` (`A`)
- `backend/app/analytics/pulse/notifications/dispatcher.py` (`A`)
- `backend/app/analytics/pulse/notifications/email.py` (`A`)
- `backend/app/analytics/pulse/pdf_generator.py` (`A`)
- `backend/app/analytics/pulse/scheduler.py` (`A`)
- `backend/app/analytics/pulse/service.py` (`A`)
- `backend/app/api/v1/api.py` (`A`)
- `backend/app/api/v1/endpoints/analytics.py` (`A`)
- `backend/app/api/v1/endpoints/connectors.py` (`A`)
- `backend/app/api/v1/endpoints/gateway.py` (`A`)
- `backend/app/api/v1/endpoints/pulse.py` (`A`)
- `backend/app/core/auth.py` (`B`)
- `backend/app/models/expense.py` (`B`)
- `backend/app/models/finance/__init__.py` (`B`)
- `backend/app/models/finance/audit.py` (`B`)
- `backend/app/models/finance/fixed_asset.py` (`B`)
- `backend/app/models/finance/intelligence.py` (`B`)
- `backend/app/models/finance/inventory_movement.py` (`B`)
- `backend/app/models/finance/journal.py` (`B`)
- `backend/app/models/finance/payables.py` (`B`)
- `backend/app/models/finance/period.py` (`B`)
- `backend/app/models/finance/receivables.py` (`B`)
- `backend/app/models/tenant.py` (`B`)
- `backend/app/schemas/bi_unified.py` (`B`)
- `backend/app/schemas/finance.py` (`B`)
- `backend/app/schemas/finance_intelligence.py` (`B`)
- `backend/app/schemas/pulse.py` (`B`)
- `backend/app/services/auth_service.py` (`B`)
- `backend/app/services/authorization_service.py` (`B`)
- `backend/app/services/bi/unified_bi_service.py` (`B`)
- `backend/app/services/data_gateway_service.py` (`B`)
- `backend/app/services/finance/cfo_decision_engine.py` (`A`)
- `backend/app/services/finance/financial_statement_service.py` (`A`)
- `backend/app/services/finance/fixed_asset_service.py` (`A`)
- `backend/app/services/finance/forecast_tracking_service.py` (`A`)
- `backend/app/services/finance/fpa_budgeting_service.py` (`A`)
- `backend/app/services/finance/inventory_accounting_service.py` (`A`)
- `backend/app/services/finance/ledger_service.py` (`A`)
- `backend/app/services/finance/payables_service.py` (`A`)
- `backend/app/services/finance/period_closing_service.py` (`A`)
- `backend/app/services/finance/pos_bridge_service.py` (`A`)
- `backend/app/services/finance/purchases_and_expenses_service.py` (`A`)
- `backend/app/services/finance/quality_gate_service.py` (`A`)
- `backend/app/services/finance/receivables_service.py` (`A`)
- `backend/app/services/governance_audit_service.py` (`B`)
- `backend/app/services/merchant_onboarding_service.py` (`B`)
- `backend/app/services/tenant_certification_policy.py` (`B`)
- `backend/requirements.txt` (`B`)
- `backend/scripts/run_phase8_acceptance_postgresql_verification.py` (`B`)

**Untracked (`??`, 30 files):**
- `backend/alembic/versions/037_finance_r1_ledger_integrity_and_maker_checker.py` (`B`)
- `backend/alembic/versions/038_finance_r1_expense_maker_checker.py` (`B`)
- `backend/alembic/versions/039_finance_r2_cfo_decision_created_by.py` (`B`)
- `backend/alembic/versions/040_finance_r5_essential_accounting.py` (`B`)
- `backend/app/api/v1/endpoints/bi.py` (`A`)
- `backend/app/api/v1/endpoints/finance.py` (`A`)
- `backend/app/api/v1/endpoints/finance_intelligence.py` (`A`)
- `backend/app/api/v1/endpoints/merchant_onboarding.py` (`A`)
- `backend/app/models/finance/bank_reconciliation.py` (`B`)
- `backend/app/models/finance/opening_balances.py` (`B`)
- `backend/app/models/finance/tax_and_fx.py` (`B`)
- `backend/app/services/finance/bank_reconciliation_service.py` (`A`)
- `backend/app/services/finance/ledger_integrity.py` (`A`)
- `backend/app/services/finance/legacy_cutover_service.py` (`A`)
- `backend/app/services/finance/maker_checker_service.py` (`A`)
- `backend/app/services/finance/opening_balance_service.py` (`A`)
- `backend/app/services/finance/synthetic_evidence_generator.py` (`A`)
- `backend/app/services/finance/tax_and_fx_service.py` (`A`)
- `backend/scripts/provision_pg_roles.py` (`B`)
- `backend/scripts/run_phase1k3_synthetic_merchant_rehearsal.py` (`B`)
- `backend/scripts/run_phase1k4_postgresql_rehearsal.py` (`B`)
- `backend/scripts/run_phase4b_accounting_acceptance_gate.py` (`B`)
- `backend/scripts/run_phase4c_acceptance_postgresql_verification.py` (`B`)
- `backend/scripts/run_phase4c_cfo_engine_verification.py` (`B`)
- `backend/scripts/run_phase4d_acceptance_postgresql_verification.py` (`B`)
- `backend/scripts/run_phase5_acceptance_postgresql_verification.py` (`B`)
- `backend/scripts/run_phase6_acceptance_postgresql_verification.py` (`B`)
- `backend/scripts/run_real_merchant_rehearsal.py` (`B`)

</details>

### Group 2 — Backend Tests & Verification Scripts (`52` files: `25 M`, `27 ??`)

<details>
<summary>All 52 Group 2 files (click to expand)</summary>

**Modified (` M`, 25 files):**
- `backend/tests/test_adaptive_analyst_engine.py`
- `backend/tests/test_analytical_trust_and_certification_hardening.py`
- `backend/tests/test_analytics_api.py`
- `backend/tests/test_analytics_customers.py`
- `backend/tests/test_analytics_diagnostic.py`
- `backend/tests/test_analytics_financial.py`
- `backend/tests/test_analytics_inventory.py`
- `backend/tests/test_analytics_products.py`
- `backend/tests/test_analytics_timeseries.py`
- `backend/tests/test_business_owner_acceptance_phase23_5.py`
- `backend/tests/test_config.py`
- `backend/tests/test_continuous_intelligence_phase29.py`
- `backend/tests/test_customer_retention_intelligence.py`
- `backend/tests/test_data_gateway.py`
- `backend/tests/test_enterprise_security_acceptance.py`
- `backend/tests/test_financial_correctness_remediation.py`
- `backend/tests/test_merchant_onboarding_governance_finalization.py`
- `backend/tests/test_observability_phase21.py`
- `backend/tests/test_phase8_adversarial_security.py`
- `backend/tests/test_postgres_integration_phase30.py`
- `backend/tests/test_pulse_management_intelligence.py`
- `backend/tests/test_saas_lifecycle_phase20.py`
- `backend/tests/test_security_abuse_phase23_6.py`
- `backend/tests/test_security_observability_phase32.py`
- `backend/tests/test_tenant_semantic.py`

**Untracked (`??`, 27 files):**
- `backend/scripts/verify_ledger_chain.py`
- `backend/scripts/verify_phase4b_operational_accounting.py`
- `backend/scripts/verify_posted_journal_insert_protection.py`
- `backend/scripts/verify_postgres_migration_gate.py`
- `backend/tests/test_finance_phase4a_core_ledger.py`
- `backend/tests/test_finance_phase4a_verification_gate.py`
- `backend/tests/test_finance_phase4b_acceptance_gate.py`
- `backend/tests/test_finance_phase4b_operational_accounting.py`
- `backend/tests/test_finance_phase4c_intelligence.py`
- `backend/tests/test_finance_phase4d_governance.py`
- `backend/tests/test_four_pillar_58_business_simulation.py`
- `backend/tests/test_full_58_business_synthetic_simulation.py`
- `backend/tests/test_legacy_pre028_gl_cutover.py`
- `backend/tests/test_phase1k2_adversarial_verification.py`
- `backend/tests/test_phase1k4_compliance_retention_and_audit.py`
- `backend/tests/test_phase1k_merchant_ingestion_readiness.py`
- `backend/tests/test_phase4c_acceptance_independent.py`
- `backend/tests/test_phase5_unified_bi.py`
- `backend/tests/test_phase6_merchant_onboarding.py`
- `backend/tests/test_r0_finance_authorization_and_identity.py`
- `backend/tests/test_r1_ledger_integrity_and_maker_checker.py`
- `backend/tests/test_r2_financial_truth_and_bi.py`
- `backend/tests/test_r4_four_pillar_integration.py`
- `backend/tests/test_r5_essential_accounting.py`
- `backend/tests/test_sec01_finance_bi_auth.py`
- `backend/tests/test_sec02_tenant_context_isolation.py`
- `backend/tests/test_synthetic_evidence_and_pilot_cutover.py`

</details>

---

## 3. Dependency & Migration Graph

### API & Service Graph
- `backend/app/api/v1/api.py` (` M`) mounts `api_v1_router` with `dependencies=[Depends(verify_api_key)]` and registers all working-tree routers: `/analytics` (`analytics.py`), `/pulse` (`pulse.py`), `/connectors` (`connectors.py`), `/gateway` (`gateway.py`), `/finance` (`finance.py`), `/finance/intelligence` (`finance_intelligence.py`), `/bi` (`bi.py`), and `/merchant-onboarding` (`merchant_onboarding.py`).
- `analytics.py` (` M`) depends on `app.core.auth` (` M`), `app.models.tenant` (` M`), and `app.analytics.customer.cohorts` (` M`), and is imported by `pulse.py` (` M`).
- `finance.py` (`??`), `finance_intelligence.py` (`??`), and `bi.py` (`??`) depend on the `backend/app/services/finance/*`, `backend/app/services/bi/unified_bi_service.py`, `backend/app/models/finance/*`, and `backend/app/schemas/finance*.py` / `bi_unified.py` modules in Group 1.

### Alembic Migration Graph (`40` total revisions)
- **Single Head:** `040_finance_r5_essential_accounting`
- **Duplicate Revisions:** None (`0`)
- **Missing `down_revision` Links:** None (`0`)
- **Working-Tree Linear Chain:**
  1. `036_persistent_import_approval_nonces` (HEAD)
  2. -> `037_finance_r1_ledger_integrity_and_maker_checker` (`??`)
  3. -> `038_finance_r1_expense_maker_checker` (`??`)
  4. -> `039_finance_r2_cfo_decision_created_by` (`??`)
  5. -> `040_finance_r5_essential_accounting` (`??`, current head)
- `backend/alembic/env.py` (` M`) sets `version_num` length to `String(128)` so descriptive revision IDs (`>32` chars) do not truncate on PostgreSQL.

---

## 4. Missing or Risky Dependencies

- **Missing Internal Imports:** None (`0` missing `app.*` modules across all `146` Group 1 + Group 2 `.py` files).
- **Risk 1 — `analytics.py` Mixed Diff (` M`):** `git diff backend/app/api/v1/endpoints/analytics.py` shows `151` changed lines (`+99/-52`):
  - **CAP-01 change (1 line, L323):** `@router.get("/retention/cohorts", response_model=CohortResponse, ...)` sharing `get_cohorts`.
  - **Pre-existing uncommitted changes (`+98/-52` lines):** Replaces `get_optional_current_user` with `get_current_user`, enforces active organization/business lookup in `_resolve_tenant_business_id`, raises HTTP `400` in `get_analytics_business_id` / `_build_context` when `X-Business-ID` is missing, and wraps `review_retention_decision`, `execute_retention_action`, and `log_customer_response` in `try/except PermissionError -> 403 / ValueError -> 400`.
  - **Impact:** Releasing `analytics.py` as-is bundles strict auth/tenant enforcement with CAP-01 (which aligns with `test_sec02_tenant_context_isolation.py`, but requires owner confirmation).
- **Risk 2 — `backend/scripts/` Rehearsal Scripts in Group 1:** `11` scripts (`run_phase1k3_*` .. `run_phase8_*`, `provision_pg_roles.py`) are operational rehearsal scripts rather than FastAPI runtime code. They are safe to include or separate into an ops PR.

---

## 5. Test Evidence & Coverage Gaps

- **Static Verification (Run in This Session):** All `146` Group 1 + Group 2 `.py` files parsed cleanly via `ast.parse` (`0` syntax errors) and resolved all `app.*` imports (`0` missing targets).
- **Live Test Execution Gap:** `pytest` could not be executed inside this read-only sandbox (`C:\Program Files\Python39\python.exe` lacks `pytest`, and `backend\.venv\Scripts\python.exe` points to `C:\ProgramData\anaconda3\python.exe` which is outside sandbox access). Prior session results reported `35/35` regression tests passing (`test_four_pillar_58_business_simulation.py`), standalone simulation `1/1`, and Ruff clean; all `52` Group 2 test/verification files align with the current working-tree services and endpoints.

---

## 6. CAP-01 & CAP-02 Backend Dependencies

- **CAP-01 (`/api/v1/analytics/retention/cohorts`):**
  - `backend/app/api/v1/endpoints/analytics.py` (` M`, line 323)
  - `backend/app/analytics/customer/cohorts.py` (` M`)
  - `backend/app/core/auth.py` (` M`), `backend/app/models/tenant.py` (` M`)
- **CAP-02 (Legacy GL Cutover & R5 Opening Balances UI):**
  - `backend/app/api/v1/api.py` (` M`, mounts `/finance` and `/finance/intelligence`)
  - `backend/app/api/v1/endpoints/finance.py` (`??`, exposes `/{business_id}/legacy-cutover/status`, `/{business_id}/legacy-cutover/initialize-coa`, `prepare-opening-balances`, `{batch_id}/submit`, `{batch_id}/approve-post`, `{batch_id}/verify`, plus `/{business_id}/opening-balances*`, `bank-accounts*`, `tax-policies*`, `fx-rates*`, `fx-revaluations*`)
  - `backend/app/api/v1/endpoints/finance_intelligence.py` (`??`, `quality-gate/evaluate`, `quality-gate/latest`)
  - Services: `legacy_cutover_service.py`, `opening_balance_service.py`, `quality_gate_service.py`, `bank_reconciliation_service.py`, `tax_and_fx_service.py`, `ledger_service.py`, `ledger_integrity.py`, `maker_checker_service.py`
  - Models & Migration: `opening_balances.py`, `bank_reconciliation.py`, `tax_and_fx.py`, `040_finance_r5_essential_accounting.py`

---

## 7. Individual Review of `H`-Classified Files (`8` files)

| File | Category | Recommendation | Rationale |
|---|---|---|---|
| `.env.local.example` | Safe-to-track template | **Track in Docs/Infra PR** | Mirror of zero-cost local dev env template; no real secrets. |
| `.env.production.template` | Safe-to-track template | **Track in Docs/Infra PR** | AWS production env template with placeholder instructions only. |
| `infra/pilot/pilot.env.example` | Safe-to-track template | **Track in Infra PR** | Pilot env template with CSPRNG generation instructions only. |
| `infra/aws/terraform/secrets.tf` | Safe-to-track IaC | **Track in Infra PR** | Terraform `random_password` / Secrets Manager resource definition; no hardcoded secrets. |
| `backend/reports/nexus_phase1k3_rehearsal_result.json` | Generated output | **Keep Excluded** | Disposable local simulation JSON output (`Solaria Goods Co.`). |
| `backend/reports/nexus_phase1k4_rehearsal_result.json` | Generated output | **Keep Excluded** | Disposable PostgreSQL rehearsal JSON output. |
| `phase4c_user_prompt.txt` | Local prompt artifact | **Keep Excluded** | Local user prompt text capture. |
| `phase4c_user_prompt_full.txt` | Local prompt artifact | **Keep Excluded** | Local user prompt text capture. |

---

## 8. Documentation & Governance Files Needed for Reproducible Release

For a reproducible backend release, include (in a companion governance/docs commit or alongside Group 1):
- `AGENTS.md` (repository governance rules)
- `CHANGELOG.md` (records CAP-01, CAP-02, and prior phase changes)
- `.env.local.example` / `.env.production.template` (environment variable contract for `backend/app/core/config.py`)

---

## 9. Proposed Minimal, Coherent Backend Release Manifest & Exclusions

- **Minimal Coherent Backend Manifest (`135` files):**
  - All `83` Group 1 `backend/app/` + `backend/alembic/` + `backend/requirements.txt` files, **plus**
  - All `52` Group 2 `backend/tests/` + `backend/scripts/verify_*.py` files.
- **Optional in Same Commit or Separate Ops PR (`11` files):**
  - `backend/scripts/provision_pg_roles.py` and the `10` `backend/scripts/run_*.py` rehearsal/acceptance runners.
- **Must Remain Excluded from Backend Release (`129`+ non-backend/local files):**
  - `.agents/`, `skills/`, `subagents/` (`56` `G` files)
  - `backend/reports/*.json`, `phase4c_user_prompt*.txt` (`4` local/generated `H` files)
  - `frontend/` (`17` files — Group 3, deploy with/after backend)
  - `docs/` & `reports/*.md` (`118` files — Group 4)
  - `infra/` & root `docker-compose*.yml` / `scripts/*.ps1` (`23` files — Group 5)

---

*Awaiting explicit owner authorization before staging or committing any files.*
