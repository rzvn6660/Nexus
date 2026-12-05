# NEXUS — Final Release Manifest and Git Ownership Reconciliation

**Generated:** 2026-12-05  
**Repository:** `c:\Users\rizvi\nexus`  
**Mode:** Strictly read-only Git reconciliation and release-manifest planning. Zero files edited, staged, committed, pushed, or reset.

---

## 10. Final Verdict

**Verdict: `READY FOR OWNER GIT AUTHORIZATION`**

All `381` working-tree entries are accounted for and reconciled, `544/544` Group 2 backend tests pass across SQLite (`520/520`) and isolated PostgreSQL `16.15` + `pgvector 0.8.6` (`24/24`), both CAP-01 (backend) and CAP-02 (frontend) are verified live in staging with `58/58` businesses preserved as `UNINITIALIZED_PRE_028_GL`, and clean logical commit groups are ready for owner authorization.

---

## 1. Current Git Baseline & Reconciliation

- **Branch:** `feat/phase1g-watermark-migration-rehearsal`
- **HEAD:** `bbb1baf fix(backup): restore AES-256-GCM backup crypto core and Phase 7 verification suites`
- **Working-Tree Count:** **381 entries** (`106` modified ` M`, `275` untracked `??`, `0` staged)
- **Delta vs. 370-Entry Baseline (`nexus_working_tree_classification_inventory_370.csv`):**
  - **+11 new report/CSV files** added under `docs/reports/` (`nexus_working_tree_ownership_and_release_boundary_map.md`, `nexus_working_tree_classification_inventory_370.csv`, `nexus_backend_release_boundary_validation.md`, `nexus_final_backend_release_verification.md`, `nexus_backend_release_blocker_repair_results.md`, `nexus_final_backend_quality_and_test_gap_assessment.md`, `nexus_isolated_postgres_test_verification.md`, `nexus_isolated_postgres_test_repair_results.md`, `nexus_controlled_staging_verification.md`, `nexus_cap01_staging_backend_update.md`, `nexus_cap02_staging_frontend_update.md`).
  - **3 test files** received targeted blocker repairs (`backend/tests/test_config.py`, `backend/tests/test_full_58_business_synthetic_simulation.py`, `backend/tests/test_postgres_integration_phase30.py`), all passing `pytest` and Ruff `E9,F`.

---

## 2. Complete File Classification Totals (`A`–`H`, 381 Entries)

| Code | Category | ` M` | `??` | Total | Release Disposition |
|---|---|---:|---:|---:|---|
| **A** | Application implementation (`backend/app/**` minus `analytics.py`, `frontend/src/**`) | 71 | 22 | **93** | **Include** (Commit Groups 1 & 3) |
| **B** | Runtime dependencies & configuration (`alembic/`, `requirements.txt`, compose, `.env.*.example`/`.template`, `scripts/start|stop_local.ps1`) | 6 | 6 | **12** | **Include** (Commit Groups 1 & 5) |
| **C** | Automated tests & verification scripts (`backend/tests/**`, `backend/scripts/verify_*.py`) | 25 | 27 | **52** | **Include** (Commit Group 2) |
| **D** | Documentation & release evidence (`docs/**`, `reports/*.md`, `AGENTS.md`, `CHANGELOG.md`, root manuals) | 1 | 132 | **133** | **Include** (Commit Group 4) |
| **E** | Infrastructure & deployment assets (`infra/**`, `backend/scripts/run_*.py`, `provision_pg_roles.py`) | 2 | 28 | **30** | **Include** (Commit Group 5) |
| **F** | Agent customizations & local skills (`.agents/`, `skills/`, `subagents/`) | 0 | 56 | **56** | **Exclude** (User-owned IDE tooling) |
| **G** | Generated artifacts & local-only files (`backend/reports/*.json`, `phase4c_user_prompt*.txt`) | 0 | 4 | **4** | **Exclude** (Local/disposable) |
| **H** | Mixed or uncertain ownership (`backend/app/api/v1/endpoints/analytics.py`) | 1 | 0 | **1** | **Include in Group 1** (Per owner decision #1) |
| **Total** | | **106** | **275** | **381** | **321 Release / 60 Excluded** |

---

## 3. Exact Proposed Release Manifest (`321` Files) & `60` Exclusions

- **Included in Release Manifest (`321` files):**
  - Backend implementation + migrations + `requirements.txt` (`83` files: `76 A` + `1 H` (`analytics.py`) + `6 B` (`alembic/env.py`, `037`–`040`, `requirements.txt`)).
  - Backend tests + `verify_*.py` (`52 C` files).
  - Frontend Four-Pillar + CAP-02 UI (`17 A` files under `frontend/src/`).
  - Documentation, governance & evidence (`133 D` files, plus this new report `nexus_final_release_manifest_and_git_plan.md`).
  - Infrastructure, compose, local scripts, env templates & rehearsal tools (`36` files: `30 E` + `6 B` compose/scripts/env templates).
- **Excluded (`60` files — Do Not Commit):**
  - `56 F` files: `.agents/` (`28`), `skills/` (`25`), `subagents/` (`3`) — workspace agent customizations.
  - `4 G` files: `backend/reports/nexus_phase1k3_rehearsal_result.json`, `backend/reports/nexus_phase1k4_rehearsal_result.json`, `phase4c_user_prompt.txt`, `phase4c_user_prompt_full.txt`.

---

## 4. Proposed Commit Groups, Dependencies & Suggested Messages

1. **Group 1 — Core Backend Implementation & Schema (`83` files: `76 A` + `1 H` + `6 B`)**
   - *Files:* All `backend/app/**` (`api.py`, `analytics.py`, `bi.py`, `finance.py`, `finance_intelligence.py`, `merchant_onboarding.py`, `pulse.py`, `connectors.py`, `gateway.py`, `core/auth.py`, `models/**`, `schemas/**`, `services/**`, `analytics/**`), `backend/alembic/env.py`, `backend/alembic/versions/037`–`040`, `backend/requirements.txt`.
   - *Dependencies:* None (foundational).
   - *Mixed Ownership / Risk:* `backend/app/api/v1/endpoints/analytics.py` (`H`) bundles 1-line CAP-01 `/retention/cohorts` with `+98/-52` auth/error-handling edits (owner-approved to ship together).
   - *Suggested Message:* `feat(backend): add Finance Brain R5, Legacy GL Cutover, Unified BI, and CAP-01 retention cohorts`

2. **Group 2 — Backend Test & Verification Suite (`52 C` files)**
   - *Files:* All `48` `backend/tests/test_*.py` + `4` `backend/scripts/verify_*.py`.
   - *Dependencies:* Requires Group 1.
   - *Suggested Message:* `test(backend): add R0-R5, four-pillar, legacy cutover, and PostgreSQL integration suites`

3. **Group 3 — Frontend Four-Pillar & CAP-02 UI (`17 A` files)**
   - *Files:* All `17` modified/untracked files under `frontend/src/` (`App.tsx`, `Sidebar.tsx`, `FinanceBrainPage.tsx`, `R5AccountingWorkspace.tsx`, `financeIntelligence.ts`, `unifiedBI.ts`, `merchantOnboarding.ts`, etc.).
   - *Dependencies:* Requires Group 1 backend endpoints.
   - *Suggested Message:* `feat(frontend): add Finance Brain R5 workspace, Unified BI, and read-only CAP-02 cutover status`

4. **Group 4 — Governance, Documentation & Release Evidence (`133 D` files + this manifest)**
   - *Files:* `AGENTS.md`, `CHANGELOG.md`, `NEXUS_*.md`, `docs/**` (including `legacy_reconciliation_evidence_pack/`, `synthetic_simulation_pack/`, `docs/reports/*`), `reports/*.md`.
   - *Dependencies:* Independent; land after Groups 1–3.
   - *Suggested Message:* `docs(release): add legacy reconciliation pack, simulation evidence, and verification reports`

5. **Group 5 — Infrastructure, Compose & Operational Tools (`36` files: `30 E` + `6 B`)**
   - *Files:* `docker-compose.yml`, `docker-compose.local.yml`, `.env.local.example`, `.env.production.template`, `scripts/start_local.ps1`, `scripts/stop_local.ps1`, `infra/staging/docker-compose.staging.yml`, `infra/pilot/*`, `infra/aws/terraform/*`, `backend/scripts/provision_pg_roles.py`, `backend/scripts/run_*.py` (`10` rehearsal scripts).
   - *Dependencies:* Independent ops/infra PR after Groups 1–3.
   - *Suggested Message:* `ops(infra): add staging/pilot compose, Terraform AWS IaC, and rehearsal scripts`

---

## 5. CAP-01 / CAP-02 & Release Completeness Verification

- **CAP-01 Retention Cohort API:** `analytics.py:323` -> `cohorts.py` -> `core/auth.py` -> `models/tenant.py` (verified in Group 1 + `test_four_pillar_58_business_simulation.py` + live staging `200 OK`).
- **CAP-02 Legacy GL Cutover UI:** `R5AccountingWorkspace.tsx` -> `financeIntelligence.ts` -> `finance.py` (`/{business_id}/legacy-cutover/status`) -> `legacy_cutover_service.py` + `quality_gate_service.py` (verified read-only + blocked readiness in staging `200 OK`).
- **All 10 Required Capabilities Complete:** Finance Brain essential accounting, Legacy pre-028 GL (`58/58` `UNINITIALIZED_PRE_028_GL`), Intelligence & Unified BI, Retention, Pulse, Auth/RBAC/Tenant Isolation, Alembic migrations `001`–`040`, and AES-256-GCM backup/recovery (`bbb1baf` + `nexus_pilot_20261203_153055`) are all present with `0` missing internal imports.

---

## 6. Remaining Technical & Operational Risks

1. **Ruff Lint Debt (Non-Blocking):** `427` `F`-rule items (`401 F401`, `25 F841`, `1 F541`; `0` `E9`/`F821`) and `1,289` style items remain in the `134` backend manifest `.py` files.
2. **Untracked Tooling (`60` files):** `.agents/`, `skills/`, `subagents/`, `backend/reports/*.json`, and `phase4c_user_prompt*.txt` will remain untracked in the working tree unless `.gitignore`d by owner decision.
3. **Commit Atomicity:** Groups 1 & 2 (`135` backend files) should be committed together (or Group 1 immediately followed by Group 2) so CI remains green.

---

## 7. Recommended Commit Order

1. **Group 1 + Group 2** (`135` backend + test files) — core backend & `544/544` test suite
2. **Group 3** (`17` frontend files) — CAP-02 & Four-Pillar UI
3. **Group 4** (`134` docs/governance/evidence files) — audit trail & reports
4. **Group 5** (`36` infra/ops/rehearsal files) — deployment & operational scripts
*(Keep `60` `F`/`G` files excluded.)*

*Stopped after report creation. Awaiting explicit owner authorization to stage or commit.*
