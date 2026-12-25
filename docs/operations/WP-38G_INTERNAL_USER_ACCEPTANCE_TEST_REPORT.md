# WP-38G — Facilitated Internal User Acceptance Test Report

Date: 2026-12-25
Release Commit: **`4ce2e5158c7b2dbea9a2d77302902236ad38e4f2`**
Backend Image: `sha256:c70152251b7e2f78485f4107e581c3dca971e891f49fcf5c97924bbc618b9262`
Frontend Image: `sha256:3625ed0ac8fe575b5b64a8b7abc909b1e894fdbfabc9e7026501098f48533fc4`
Final Decision: **`CONDITIONAL PASS`** *(All `UAT-01` through `UAT-08` executed live via Playwright UI + staging APIs with **`0` console errors, `0` page errors, `0` HTTP 5xx, and `0` P0/P1 staging defects**; conditional on known P2 feature gaps `WP38C-01` / `WP38D-01` and final business-user sign-off.)*

> **Readiness Separation:**
> - **Internal Staging Application (`http://127.0.0.1:3001`):** Ready for controlled internal company use with synthetic/onboarding workflows.
> - **Real `NEXUS Internal Pilot` Accounting Activation:** Remains **`NO-GO`** pending external signed `WP24-01..03` evidence.
> - **Production / Public SaaS Readiness:** Separate decision — NOT claimed by this staging UAT report.

## 1. Pre-UAT Verification

- `GET http://127.0.0.1:3001/api/v1/health/live` -> **`200`**
- `GET http://127.0.0.1:3001/api/v1/metrics` (unauth, `METRICS_AUTH_TOKEN` unset) -> **`403`**
- All `6/6` staging containers `healthy`, `alembic=044_account_recovery`, `scheduler=false`, `LLM=false`, `REDIS_FAIL_CLOSED=true`.

## 2. UAT-01 Through UAT-08 Results Matrix

Synthetic environment: 2 disposable orgs (`UAT Demo Org A`, `UAT Demo Org B`), 2 businesses (`AED` & `USD`), 6 synthetic `.test` accounts (`owner`, `admin`, `member`, `viewer`, `compliance_officer`, `owner_b`), all cleaned up afterward.

| Test ID | Roles | Method | Expected Outcome | Actual Outcome | Status |
|---|---|---|---|---|---|
| **`UAT-01`** | Owner | Playwright UI + API + Mailpit | Login, forgot-password, NEXUS-branded email (zero Pulse), reset, old JWT `401`, replay `400`, fresh login `200` | UI login -> `http://127.0.0.1:3001/`; Mailpit `"Reset your NEXUS password"`, zero Pulse text, `old_jwt=401`, `replay=400`, `fresh_login=200` | **PASS** |
| **`UAT-02`** | Owner | Playwright UI + API | View org context, 2 permitted orgs, deny Org B member mgmt (viewer role in Org B) | Dashboard loaded; `/auth/me` returned `2` orgs; Org B member mgmt -> `403` | **PASS** |
| **`UAT-03`** | Owner / Admin | Playwright UI + API | List members, dup `409`, admin demote owner `403`, valid role updates `200`, audit logged | `list=200`, `dup=409`, `adm_demote_owner=403`, `role_updates=2`, `audit=2` (`ORG_MEMBER_ROLE_UPDATE`) | **PASS** *(email invite gap open: `WP38C-01`)* |
| **`UAT-04`** | Owner, Admin, Member, Viewer, Compliance, Owner B | API RBAC Matrix | 5 Org A roles read `200`; Viewer/Comp/Member denied member mgmt `403`; Viewer finance POST `403`; Owner B denied `403` | Exact expected status codes across all checks | **PASS** |
| **`UAT-05`** | Member, Owner, Owner B | API Ingestion | Valid CSV dry-run `200`, `.exe` `400`, `persist=true` `400`, own quality `200`, cross-tenant `403` | `valid=200`, `.exe=400`, `persist=400`, `own_quality=200`, `cross_tenant=403` | **PASS** |
| **`UAT-06`** | Owner | Playwright UI (`1440×900`) | `/`, `/analytics`, `/finance` render with no horizontal overflow | All `3` routes `NO_OVERFLOW=True`, `0` console/page/5xx errors | **PASS** |
| **`UAT-07`** | Viewer, Owner B | API | `/metrics` `403`, BI overview Viewer `200`, cross-tenant `403` | `metrics=403`, `bi_viewer=200`, `bi_cross_tenant=403` | **PASS** *(generic CSV export open: `WP38D-01`)* |
| **`UAT-08`** | Owner | Playwright UI (`390×844` mobile) | Mobile home & finance navigation, no overflow, `0` errors | `home_no_ov=True`, `fin_no_ov=True`, `CONSOLE_ERRORS=0`, `PAGE_ERRORS=0`, `SERVER_5XX=0` | **PASS** |

### Evidence Screenshots (Artifact Directory — Outside Git Repo)
- `C:\Users\rizvi\.gemini\antigravity\brain\ecf7cfb7-948c-4ba8-a5a2-5451c22e3667\wp38g_uat02_owner_dashboard.png`
- `C:\Users\rizvi\.gemini\antigravity\brain\ecf7cfb7-948c-4ba8-a5a2-5451c22e3667\wp38g_uat03_settings.png`
- `C:\Users\rizvi\.gemini\antigravity\brain\ecf7cfb7-948c-4ba8-a5a2-5451c22e3667\wp38g_uat06_finance_desktop.png`
- `C:\Users\rizvi\.gemini\antigravity\brain\ecf7cfb7-948c-4ba8-a5a2-5451c22e3667\wp38g_uat08_mobile_finance.png`

## 3. Issue Register & Remaining Feature Gaps

| ID | Sev | Gap / Finding | Impact |
|---|---|---|---|
| `WP38A-01` | **P1 (external)** | Signed `WP24-01..03` documents missing | Blocks real `NEXUS Internal Pilot` accounting activation only |
| `WP38C-01` | **P2** | No email-based invitation lifecycle (token/expiry/resend/revoke) | Admins can only add already-registered users |
| `WP38C-02` | **P2** | No per-org membership `is_active` toggle | Members must be removed/re-added instead of suspended |
| `WP38D-01` | **P2** | No generic CSV export endpoint for arbitrary gateway datasets | Users rely on Pulse PDF/HTML & finance exports |
| `WP38A-02` | **P2** | CSP is `Report-Only`; HSTS off on HTTP staging | Harden before public HTTPS production |
| `WP38A-03` | **P2** | Backups are local-only | Add encrypted offsite replication before production |

## 4. Cleanup & Final Staging Invariants

- `CLEANUP_UAT=PASS`: Removed `2` synthetic orgs, `2` businesses, `6` users, `7` memberships, reset token & Mailpit message (immutable audit history preserved).
- **Exact baseline restored:** `alembic=044_account_recovery`, `users=96`, `orgs=111`, `businesses=113`, `journals=36`, `lines=87`, `ob=0`, `tokens=0`, `nonzero_tv=0`.
- **All `6/6` containers `healthy`** (`scheduler=false`, `LLM=false`, `REDIS_FAIL_CLOSED=true`).
- Zero deployments, migrations, financial postings, accounting activation, production access, commits, or pushes.

## 5. Recommended `WP-38H` Actions

1. Collect human stakeholder review of the 4 screenshots & UAT report for formal internal-use sign-off.
2. Optionally prioritize `WP38C-01` (email invitations migration + Mailpit flow) and `WP38D-01` (streaming generic CSV export with formula-injection protection).
3. Keep real `NEXUS Internal Pilot` accounting activation gated on signed `WP24-01..03` evidence, and handle production TLS/HSTS + offsite backups as a separate production-readiness track.
