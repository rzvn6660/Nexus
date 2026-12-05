# NEXUS — Read-Only Working-Tree Ownership & Release-Boundary Map

**Generated:** 2026-12-05  
**Repository:** `c:\Users\rizvi\nexus`  
**Scope:** Strictly read-only ownership, dependency, and release-boundary audit of all 370 baseline working-tree entries. No project files, Git state, databases, containers, or environment files were altered.

---

## 1. Executive Summary

- **Git Branch:** `feat/phase1g-watermark-migration-rehearsal`
- **HEAD Commit:** `bbb1baf fix(backup): restore AES-256-GCM backup crypto core and Phase 7 verification suites`
- **Baseline Working-Tree Inventory:** **370 entries** (`106` modified ` M`, `264` untracked `??`, `0` staged). Inventory count is unchanged from the prior release-state inspection.
- **Root Governance:** `AGENTS.md` is present at `c:\Users\rizvi\nexus\AGENTS.md` and intact (no nested `AGENTS.md` files found).
- **Key Finding:** **Do NOT commit all 370 entries as a single batch.** The working tree mixes:
  1. Verified release-stack code (Four-Pillar, R5 Accounting, Legacy Cutover, CAP-01, CAP-02),
  2. Pre-existing uncommitted auth/error-handling edits inside modified files such as `backend/app/api/v1/endpoints/analytics.py`,
  3. 56 user-owned agent customization files (`.agents/`, `skills/`, `subagents/`),
  4. 122 documentation, operational pack, and report files (`docs/`, `reports/`, `CHANGELOG.md`, `AGENTS.md`), and
  5. 8 local/generated/template artifacts (`phase4c_user_prompt*.txt`, `backend/reports/*.json`, `.env.*.example`/`.template`, `secrets.tf`).

---

## 2. Complete 370-Entry Inventory & Classification Summary

Because a 370-row table would bloat this narrative report, the complete per-file inventory (all 370 baseline entries with `Path`, `Git Status`, `Classification`, `Functional Purpose`, `Pillar/Subsystem`, `Dependencies/Dependants`, `CAP-01/CAP-02 Needed`, `Release Stack Needed`, `Evidence`, and `Confidence`) is recorded in the companion CSV appendix:

- [nexus_working_tree_classification_inventory_370.csv](file:///c:/Users/rizvi/nexus/docs/reports/nexus_working_tree_classification_inventory_370.csv)

### Classification Breakdown (`A`–`I`)

| Code | Meaning | Modified (` M`) | Untracked (`??`) | Total |
|---|---|---:|---:|---:|
| **A** | Verified release-stack implementation | 47 | 19 | **66** |
| **B** | Required dependency of release-stack implementation (models, schemas, migrations, core, infra/config) | 33 | 33 | **66** |
| **C** | Tests and verification evidence | 25 | 27 | **52** |
| **D** | Documentation and operational instructions (`docs/`, `reports/`, root manuals, `AGENTS.md`, `CHANGELOG.md`) | 1 | 121 | **122** |
| **E** | Historical or superseded implementation | 0 | 0 | **0** |
| **F** | Experimental or unfinished work | 0 | 0 | **0** |
| **G** | Unrelated or independently user-owned work (`.agents/`, `skills/`, `subagents/`) | 0 | 56 | **56** |
| **H** | Generated, local, or potentially sensitive material (`backend/reports/*.json`, prompt files, `.env*` templates, `secrets.tf`) | 0 | 8 | **8** |
| **I** | Uncertain ownership — requires human review | 0 | 0 | **0** |
| **Total** | | **106** | **264** | **370** |

### Top-Level Directory Breakdown

| Directory / Root | Entry Count | Primary Classifications |
|---|---:|---|
| `backend/` | 148 | `A` (49), `B` (45), `C` (52), `H` (2) |
| `docs/` | 109 | `D` (109) |
| `.agents/` | 28 | `G` (28) |
| `skills/` | 25 | `G` (25) |
| `infra/` | 19 | `B` (17), `H` (2) |
| `frontend/` | 17 | `A` (17) |
| `<root>` | 10 | `B` (2), `D` (4), `H` (4) |
| `reports/` | 9 | `D` (9) |
| `subagents/` | 3 | `G` (3) |
| `scripts/` | 2 | `B` (2) |
| **Total** | **370** | |

---

## 3. Dependency Map

### Backend Runtime & Schema Graph
- **API Router (`backend/app/api/v1/api.py`, ` M`):** Registers both existing modified endpoints (`analytics.py`, `connectors.py`, `gateway.py`, `pulse.py`) and untracked endpoints (`bi.py`, `finance.py`, `finance_intelligence.py`, `merchant_onboarding.py`).
- **Four-Pillar & Analytics Core:**
  - `backend/app/api/v1/endpoints/analytics.py` (` M`) depends on `backend/app/core/auth.py` (` M`), `backend/app/models/tenant.py` (` M`), and `backend/app/analytics/customer/cohorts.py` (` M`), and is imported by `backend/app/api/v1/endpoints/pulse.py` (` M`).
  - `backend/app/api/v1/endpoints/bi.py` (`??`) and `backend/tests/test_four_pillar_58_business_simulation.py` (`??`) depend on `backend/app/services/bi/unified_bi_service.py` (`??`), `backend/app/services/finance/legacy_cutover_service.py` (`??`), `opening_balance_service.py` (`??`), `pos_bridge_service.py` (`??`), `quality_gate_service.py` (`??`), and `synthetic_evidence_generator.py` (`??`).
- **Database & Models:** Untracked and modified models (`tenant.py`, `expense.py`, `finance/audit.py`, etc.) and `backend/alembic/` migrations must land together with or prior to any backend API commit that queries those tables/columns.

### Frontend-to-Backend Graph
- `frontend/src/App.tsx` (` M`) and `frontend/src/components/layout/Sidebar.tsx` (` M`) route to `frontend/src/pages/FinanceBrainPage.tsx` (`??`), `PulsePage.tsx` (` M`), `RetentionPage.tsx` (` M`), `OverviewPage.tsx` (` M`), and `OnboardingPage.tsx` (` M`).
- `frontend/src/pages/FinanceBrainPage.tsx` (`??`) renders `frontend/src/components/finance/R5AccountingWorkspace.tsx` (`??`), which depends on `frontend/src/services/financeIntelligence.ts` (`??`) and `frontend/src/types/financeIntelligence.ts` (`??`).
- **Runtime Coupling:** `financeIntelligence.ts` calls R5 Accounting and Legacy Cutover API endpoints exposed by `backend/app/api/v1/endpoints/finance.py` (`??`) and `finance_intelligence.py` (`??`). The frontend CAP-02 UI cannot be released independently without those backend endpoints.

---

## 4. CAP-01 and CAP-02 Release Trace

| Capability | Files Involved | Git Status | Coupling & Risk Notes |
|---|---|---|---|
| **CAP-01** (`/retention/cohorts` alias) | `backend/app/api/v1/endpoints/analytics.py` | ` M` (151 lines `+99/-52`) | **Mixed diff:** Only 1 line at line 323 (`@router.get("/retention/cohorts", ...)` sharing `get_cohorts`) is CAP-01. The remaining `+98/-52` lines are pre-existing uncommitted `get_current_user` auth & `PermissionError`/`ValueError` error-handling changes. |
| **CAP-01 + CAP-02** (Verification) | `backend/tests/test_four_pillar_58_business_simulation.py` | `??` | Imports 10 uncommitted backend services/models (`unified_bi_service.py`, `legacy_cutover_service.py`, `opening_balance_service.py`, `pos_bridge_service.py`, `quality_gate_service.py`, `synthetic_evidence_generator.py`, `auth_service.py`, `expense.py`, `finance/audit.py`, `tenant.py`). |
| **CAP-02** (Legacy GL Cutover UI) | `frontend/src/services/financeIntelligence.ts`, `frontend/src/components/finance/R5AccountingWorkspace.tsx` | `??` | Adds `getLegacyCutoverStatus`, `initializeLegacyCoa`, and the Legacy GL Cutover Status banner on the `opening_balances` tab. Depends on `finance.py` (`??`) and `finance_intelligence.py` (`??`). |
| **Audit Trail** | `CHANGELOG.md` | `??` | Records CAP-01/CAP-02 and prior work; untracked in repo root. |

---

## 5. User-Owned and Uncertain Files

- **User-Owned Agent Tooling (`G`, 56 files):**
  - `.agents/` (28 files), `skills/` (25 files), `subagents/` (3 files).
  - These are workspace AI/IDE customization files, not NEXUS application runtime code. Leave out of application release commits unless explicitly requested.
- **Root Prompt Captures (`H`, 2 files):**
  - `phase4c_user_prompt.txt`, `phase4c_user_prompt_full.txt` (`??`). Scratch prompt files; should remain untracked or be ignored/removed only by owner decision.
- **Infrastructure & Deployment (`infra/`, 19 files; `scripts/`, 2 files):**
  - `infra/aws/terraform/` (14 files) and `infra/pilot/` (4 files) are untracked (`??`); `infra/staging/docker-compose.staging.yml` and `scripts/start_local.ps1`, `scripts/stop_local.ps1` are modified (` M`). Owner should confirm whether Terraform/pilot infra belongs in the same release PR or a separate infra PR.

---

## 6. Sensitive and Generated Material Findings

- **No raw secrets or credentials** were exposed in the working tree.
- **Templates & Terraform Definitions (`H`, 4 files):** `.env.local.example`, `.env.production.template`, `infra/pilot/pilot.env.example`, and `infra/aws/terraform/secrets.tf` are safe template/IaC definitions.
- **Properly `.gitignore`d Local Artifacts (not in working tree):** `.env`, `infra/staging/staging.env`, `backups/`, and `frontend/dist/` remain excluded by `.gitignore`.
- **Generated Artifacts (`H`, 2 files):** `backend/reports/nexus_phase1k3_rehearsal_result.json` and `backend/reports/nexus_phase1k4_rehearsal_result.json` are generated rehearsal JSON outputs and should not be committed with application code.

---

## 7. Proposed Logical Release Groups

1. **Group 1 — Core Backend Release Stack (`A` + `B` backend + `backend/alembic/`):**
   - *Scope:* `backend/app/` (`A` & `B`), `backend/alembic/` migrations, backend config (`requirements.txt`, `pyproject.toml`, etc.).
   - *Prerequisite / Blocker:* Owner review of mixed diff in `analytics.py` (confirm whether the pre-existing auth/error-handling refactor ships together with CAP-01) and verification of Alembic migration head order.
   - *Independent Releasability:* Can be committed/deployed as the foundational backend release **only if** frontend is deployed after or alongside it.
2. **Group 2 — Backend Test & Verification Suite (`C`):**
   - *Scope:* 52 test/verification files under `backend/tests/` and `backend/scripts/` (including `test_four_pillar_58_business_simulation.py`).
   - *Prerequisite:* Group 1 must be present.
   - *Independent Releasability:* Commit together with Group 1 so CI stays green.
3. **Group 3 — Frontend Four-Pillar & CAP-02 UI (`A` frontend, 17 files):**
   - *Scope:* 9 modified (` M`) + 8 untracked (`??`) files under `frontend/src/`.
   - *Prerequisite:* Group 1 backend endpoints (`analytics.py`, `finance.py`, `finance_intelligence.py`, `bi.py`, `merchant_onboarding.py`) must be deployed/merged first or simultaneously.
4. **Group 4 — Governance, Documentation & Evidence Packs (`D`, 122 files):**
   - *Scope:* `AGENTS.md`, `CHANGELOG.md`, `docs/` (including `legacy_reconciliation_evidence_pack/` and `synthetic_simulation_pack/`), `reports/*.md`, root manuals.
   - *Independent Releasability:* Fully independent of runtime code; safe as a dedicated docs PR after owner confirms which reports belong in Git.
5. **Group 5 — Infrastructure & Local Scripts (`B` infra/scripts/compose, 19 files):**
   - *Scope:* `docker-compose*.yml`, `scripts/*.ps1`, `infra/staging/`, `infra/pilot/`, `infra/aws/terraform/`.
   - *Independent Releasability:* Release in a dedicated ops/infra PR after code groups.
6. **Group 6 — Exclude / Do Not Commit (`G` + `H`, 64 files):**
   - *Scope:* `.agents/`, `skills/`, `subagents/`, `phase4c_user_prompt*.txt`, `backend/reports/*.json`.
   - *Action:* Keep excluded from release commits (optionally add to `.gitignore` with owner approval).

---

## 8. Unresolved Risks & Owner Decisions Required

1. **`analytics.py` Mixed Diff:** Confirm whether the pre-existing `get_current_user` + `PermissionError`/`ValueError` changes in `backend/app/api/v1/endpoints/analytics.py` should be committed alongside the 1-line CAP-01 `/retention/cohorts` alias, or split into a separate commit.
2. **Alembic Migration Sequence:** Confirm `alembic heads` and database upgrade path before merging Group 1 into staging/production.
3. **Agent Customizations & Prompt Captures:** Decide whether `.agents/`, `skills/`, `subagents/`, `phase4c_user_prompt*.txt`, and `backend/reports/*.json` should remain local/ignored rather than tracked in Git.
4. **Infra Scope:** Confirm whether `infra/aws/terraform/` and `infra/pilot/` should be committed to this repository or kept in a separate infrastructure PR.

---

## 9. Recommended Next Step

No Git staging, commits, branches, or file edits have been performed. **Await explicit owner authorization** on:
- Which release group(s) to stage first (recommended order: **Group 1 + Group 2** -> **Group 3** -> **Group 4** -> **Group 5**, keeping **Group 6** excluded), and
- Whether to keep `analytics.py`'s pre-existing auth/error-handling changes bundled with CAP-01.
