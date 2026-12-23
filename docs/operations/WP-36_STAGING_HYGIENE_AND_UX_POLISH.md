# WP-36 — Staging Hygiene and Minor UX Polish

Date: 2026-12-23
Baseline: `main` at `f25eda7` + uncommitted WP-35 security updates
Status: **`PASS` — Safe Local Changes Complete & Verified (Awaiting Review Before Commit/Push/Deploy)**

## 1. Issues Investigated & Fixes Implemented

| Task | Issue | Action Taken |
|---|---|---|
| **1. Duplicate org display names (`WP33C2-01`)** | `NEXUS Internal Pilot` (`2` rows: `7d1e2964-...`, `50e80db4-...`) and `Remediation Org` (`13` rows) share identical display names in staging. | **UI disambiguation only (zero DB edits/merges/deletes):** Updated `frontend/src/components/layout/TopBar.tsx` workspace switcher to display short 8-char org ID (`org.organization_id.slice(0, 8)`) alongside role & currency (e.g., `admin · AED · 7d1e2964` vs `owner · AED · 50e80db4`). Preserves all org IDs & tenant isolation. |
| **2. Nginx UTF-8 charset header (`WP33A-01`)** | `.js` bundles served as `Content-Type: application/javascript` without `; charset=utf-8`. | Added `charset utf-8;` and `charset_types text/css text/plain text/xml application/javascript application/json;` inside `http { ... }` in both `infra/docker/nginx.conf` and `frontend/nginx.conf`. API proxy config untouched. |
| **3. Readiness banner loading state (`WP34-09`)** | Cold load took >2s after `networkidle` while returning `null`. | Updated `frontend/src/components/finance/AccountingReadinessBanner.tsx` to render a neutral fail-closed loading skeleton (`data-testid="accounting-readiness-loading"`) — never fake zeroes, never false `READY`. |
| **4. Unauthenticated `/finance` landing-page exposure (`WP34-07`)** | Unauthenticated `/finance` renders the public marketing landing page. | **No data/auth defect found:** Protected API calls (`/coa`, `/invoices`, `/opening-balances`) enforce HTTP `401`; only static marketing copy renders. Kept routing unchanged. |
| **5. Viewer expired-session behavior (`WP34-05`)** | Expired JWT (`401`) showed generic unavailable message without a sign-in link. | Updated `AccountingReadinessBanner.tsx` to detect `err?.status === 401`, display `"Your session has expired. Sign in again to verify persisted accounting setup status."`, and render a `Sign In` link (`/login`, `data-testid="readiness-signin-link"`). Zero password resets or membership changes. |

## 2. Files Changed (WP-36)

- `frontend/src/components/layout/TopBar.tsx`
- `infra/docker/nginx.conf`
- `frontend/nginx.conf`
- `frontend/src/components/finance/AccountingReadinessBanner.tsx`
- `frontend/src/utils/wp36.test.ts` (new)
- `docs/operations/WP-36_STAGING_HYGIENE_AND_UX_POLISH.md` (new)
- `CHANGELOG.md`

## 3. Verification Results

| Check | Result | Exit Code |
|---|---|---:|
| `npm test` (`vitest v4.1.12`) | **PASS** — `9/9` files, `57/57` tests (`1.14s`) | `0` |
| `npm run type-check` (`tsc --noEmit`) | **PASS** | `0` |
| `npm run build` (`vite v6.4.6`) | **PASS** — `2177` modules (`4.62s`, bundle `index-CAUuYbo3.js`) | `0` |
| `git diff --check` | **PASS** (CRLF/LF warnings only) | `0` |

## 4. Remaining Blockers & Recommended Next Work Package

- **Staging DB duplicate org records:** `50e80db4-...` (`NEXUS Internal Pilot`) and `13` `Remediation Org` rows still exist in `nexus_staging_db` (kept untouched per no-DB-write boundary; UI now disambiguates them via short ID).
- **Viewer live auth (`WP-33C.8`):** Remains `BLOCKED` pending optional authorized one-time `password_hash` reset for `wp13.viewer.519422@nexus.test`.
- **Nginx `charset utf-8;` live effect:** Takes effect on the next authorized staging frontend rebuild/redeploy.
- **Recommended next work package (per WP-34 roadmap):** **`WP-37 — Password Reset & Account Recovery`** (after selective commit/push of WP-35 & WP-36).
- **Safety confirmed:** Zero commits, pushes, deployments, DB writes, migrations, password resets, financial postings, scheduler/LLM activations, or paid services.
