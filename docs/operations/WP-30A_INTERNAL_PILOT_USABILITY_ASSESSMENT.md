# WP-30A — NEXUS Internal Pilot Usability Assessment (READ-ONLY)

Date: 2026-12-22
Baseline: `main` == `origin/main` == `b3629aa` (Staging backend `sha256:0c3a8634...`, Alembic `043_wp16_finance_operations`)
Target Business: **`NEXUS Internal Pilot` (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)** — Accounting Activation **NOT AUTHORIZED (`NO-GO`)**
Assessment Mode: **READ-ONLY** (code inspection + prior WP-24/WP-29 evidence; **no** authenticated browser session available — live interactive UI results NOT fabricated)

---

## 1. Executive Summary

NEXUS's underlying accounting engine, RBAC, Maker/Checker controls, and PostgreSQL concurrency protections are strong (`b3629aa`, `4/4` PG16 hardening tests + `44/44` finance regressions green). However, **4 usability & pilot-readiness gaps (3 P1, 4 P2, 2 P3)** affect day-to-day internal pilot usability — most notably missing UI wiring for WP-26's `tax_policy_reference` / `PATCH /vendor-bills/{id}` flow, no unified Accounting Activation Readiness banner explaining why live posting is blocked (`WP24-01..03`), silent tab-load errors with a synthetic variance fallback comment, and a flat 33-tab horizontal navigation bar.

---

## 2. Assessment by Area

### 1. Finance Brain Navigation, States & Truthfulness
- **Finding:** [FinanceBrainPage.tsx](file:///c:/Users/rizvi/nexus/frontend/src/pages/FinanceBrainPage.tsx#L452-L492) renders **33** flat horizontal tabs (comment still reads `12-Module Sub-navigation Tabs`). Core daily workflows, setup, close, and FP&A/valuation tools share one horizontal scroll bar (`USAB-04`, **P2**). Overlapping tab labels (`Invoices & AR` vs `Receivables (AR)`, `Vendor Prepayments` vs `Accruals & Prepayments`) add confusion (`USAB-09`, **P3**).
- **Error handling:** `loadTabSpecificData` ([FinanceBrainPage.tsx:323-325](file:///c:/Users/rizvi/nexus/frontend/src/pages/FinanceBrainPage.tsx#L323-L325)) logs failures via `console.warn` only — users see no error alert or retry button (`USAB-03`, **P1**). On `forecast_actual`, failed `getForecastVariances` silently swallows the error (`// Keep synthetic default variances`, line 311).

### 2. Accounting Setup (`R5AccountingWorkspace` & WP-26 Flows)
- **What is complete on staging (`68cda3df-...`):** 40 COA accounts (`AED`, including `1310` and `2150`), open period `2027-01`.
- **What evidence is missing (NEVER estimated):** `0` bank accounts (`WP24-02`), `0` tax policies (`WP24-03`), `0` signed `2026-12-31` opening-balance documents (`WP24-01`).
- **UI Gap:** No frontend component references `tax_policy_reference` or `PATCH /vendor-bills/{id}` (`USAB-02`, **P1**). Operators converting a VAT-bearing PO in the UI will hit `400 Missing tax evidence` when trying to approve the bill.
- **Input validation friction:** [R5AccountingWorkspace.tsx:995](file:///c:/Users/rizvi/nexus/frontend/src/components/finance/R5AccountingWorkspace.tsx#L995) coerces empty `sessOpenBal` to `0` (`Number(sessOpenBal || 0)`) instead of requiring explicit input (`USAB-06`, **P2**).
- **Encoding defect:** UTF-8 mojibake (`â†’`, `â€”`) appears on 8+ lines in `R5AccountingWorkspace.tsx` (`USAB-08`, **P3**).

### 3. Team & Permissions (`TeamMembersPanel`)
- **Finding:** [TeamMembersPanel.tsx](file:///c:/Users/rizvi/nexus/frontend/src/components/settings/TeamMembersPanel.tsx#L16-L17) enforces owner/admin gating and prevents self-demotion/self-removal, but role dropdowns render raw slugs (`owner`, `admin`, `member`, `viewer`, `compliance_officer`) with no inline descriptions of Maker/Checker/Viewer accounting permissions (`USAB-05`, **P2**).
- **Provisioning UX:** Supports adding *already registered* users by email (no email invite/onboarding guidance for new users).

### 4. Accounting Readiness Visibility
- **Finding:** No consolidated Accounting Activation Readiness banner exists in Finance Brain (`USAB-01`, **P1**). Users cannot see at a glance:
  - What setup is done (40 COA, `1310`/`2150`, `2027-01` open).
  - What evidence is missing (`WP24-01..03`).
  - Which actions are blocked (`NO-GO` on OB posting / live activation).
  - Who must approve next (Owner vs independent Checker).

### 5. Synthetic vs Live Data Identification
- **Finding:** No persistent workspace badge distinguishes `NEXUS Internal Pilot` (real tenant, unactivated) from synthetic/demo tenants (`USAB-07`, **P2**). Combined with line 311's `// Keep synthetic default variances`, users need unambiguous labeling separating verified actuals, forecasts, and unavailable data.

### 6. Authenticated Browser Verification Limitation
- Per WP-29.2, existing authenticated Owner/Checker/Viewer browser sessions were unavailable (`0 / 3` profiles; port `9223` not listening). This assessment relies on static code inspection + WP-29/WP-29.1 verified smoke evidence without fabricating interactive walkthrough results.

---

## 3. Prioritized Implementation Plan (Proposed — Not Executed)

| Phase | Scope | Findings Closed | Code Change? |
|---|---|---|---|
| **WP-30B (P1 Core)** | Wire `tax_policy_reference` on PO-to-bill & draft bill edit modal (`PATCH /vendor-bills/{id}`); add visible tab error banner + remove silent synthetic fallback; add read-only Accounting Readiness banner | `USAB-01`, `USAB-02`, `USAB-03` | Yes (frontend) |
| **WP-30C (P2 UX & Safety)** | Group 33 Finance Brain tabs into logical sections (Setup / Daily Ops / Close / Intelligence); add role permission legend in `TeamMembersPanel`; require explicit bank recon opening balance; add tenant mode badge | `USAB-04`, `USAB-05`, `USAB-06`, `USAB-07` | Yes (frontend) |
| **WP-30D (P3 Polish)** | Fix UTF-8 mojibake in `R5AccountingWorkspace.tsx`; clarify overlapping tab labels | `USAB-08`, `USAB-09` | Yes (frontend) |
| **WP-29.2 Retry** | Complete authenticated 3-role browser walkthrough once sessions are available | Live UI evidence | No |

---

## 4. Safety Confirmation
- READ-ONLY assessment: zero code modifications, zero financial mutations, zero user/membership creation, zero migrations, zero deploys/restarts, zero production/scheduler/LLM activity, zero commits or pushes.
