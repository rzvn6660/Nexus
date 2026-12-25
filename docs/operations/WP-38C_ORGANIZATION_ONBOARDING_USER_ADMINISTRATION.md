# WP-38C — Organization Onboarding, User Administration & Permissions Report

Date: 2026-12-24
Baseline Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159` (`main` == `origin/main`)
Decision: **`CONDITIONAL PASS`** *(Existing onboarding, membership administration, strict 5-role RBAC hierarchy, cross-tenant isolation, self-protection, and audit logging all verified live on staging with zero P0 defects; email-based **invitation lifecycle** with pending status/expiry/resend/revoke is **MISSING** and requires a separately authorized schema migration.)*

> **Safety & Git Restrictions Honored:** Zero deployments, zero staging container restarts, zero database migrations, zero financial postings, zero accounting activation, zero production access, zero commits or pushes. Pre-existing uncommitted WP-37M `infra/staging/docker-compose.staging.yml` and WP-38B edits preserved untouched.

## 1. Executive Summary

- Live staging verification confirmed NEXUS's multi-tenant membership administration (`backend/app/api/v1/endpoints/organizations.py`) enforces strict `owner`/`admin` management, `SELECT ... FOR UPDATE` org locking for concurrent last-owner protection, self-modification blocks (`403`), cross-tenant isolation (`403`), and immutable `finance_audit_events` logging (`ORG_MEMBER_ADD`, `ORG_MEMBER_ROLE_UPDATE`, `ORG_MEMBER_REMOVE`).
- **Correction to WP-38A:** `compliance_officer` **IS** implemented in `VALID_MEMBERSHIP_ROLES`, `organizations.py`, and `TeamMembersPanel.tsx` (previously listed as absent).
- No application code or schema changes were made in WP-38C because adding true email invitations requires a new DB table & migration (requires explicit authorization per `AGENTS.md` rule 7).

## 2. Existing Capability Inventory

| Capability | Status | Source / Evidence |
|---|---|---|
| Organization creation (via signup) | **IMPLEMENTED** | `POST /api/v1/auth/signup` creates user + org + initial `owner` membership + primary business |
| Organization & business switching | **IMPLEMENTED** | `App.tsx` (`handleSwitchOrganization`, `handleSwitchBusiness`), `TopBar.tsx` |
| Business onboarding wizard (`status`, `business`, `context`, `data`, `complete`) | **IMPLEMENTED** | `backend/app/api/v1/endpoints/onboarding.py`, `OnboardingPage.tsx` |
| Organization member listing (`owner`/`admin` only) | **IMPLEMENTED** | `GET /api/v1/organizations/{organization_id}/members` |
| Add existing registered user to org | **IMPLEMENTED** | `POST /api/v1/organizations/{organization_id}/members` |
| Role updates with hierarchy & last-owner guard | **IMPLEMENTED** | `PATCH /api/v1/organizations/{organization_id}/members/{membership_id}` |
| Member removal with last-owner guard | **IMPLEMENTED** | `DELETE /api/v1/organizations/{organization_id}/members/{membership_id}` |
| Duplicate-member conflict handling | **IMPLEMENTED** | Returns `409 Conflict` |
| Self-modification / self-escalation block | **IMPLEMENTED** | Returns `403 Forbidden` on add/update/remove of own membership |
| Last-owner protection (row-locked) | **IMPLEMENTED** | `lock_org=True` + `_count_owners <= 1` -> `400 Bad Request` |
| Membership audit trail (`finance_audit_events`) | **IMPLEMENTED** | `ORG_MEMBER_ADD`, `ORG_MEMBER_ROLE_UPDATE`, `ORG_MEMBER_REMOVE` |
| **Email-based user invitations (pending status, expiry, resend, revoke)** | **MISSING** | Only existing registered users can be added; no `organization_invitations` table |
| **Membership active/inactive toggle (without deleting row)** | **MISSING** | No `is_active` / `status` column on `organization_memberships` (`users.is_active` is global) |
| **User-enumeration-free member lookup** | **PARTIALLY IMPLEMENTED** | Protected by `owner`/`admin` auth (not public), but returns `404` when email is unregistered |

## 3. Onboarding Workflow

1. **Sign up (`POST /api/v1/auth/signup`):** Creates `UserIdentity`, `Organization`, `OrganizationMembership(role='owner')`, and primary `Business` atomically.
2. **Step 1 — Configure Business (`POST /api/v1/onboarding/business`):** Name, industry, country, currency, timezone, business type, fiscal year start (`onboarding_step = "business_configured"`).
3. **Step 2 — Business Context (`POST /api/v1/onboarding/context`):** Optional summary/KPIs/terminology or `skip: true`.
4. **Step 3 — Connect Data (`POST /api/v1/onboarding/data`):** Tenant-isolated CSV/XLSX upload, profiling & readiness report (`onboarding_step = "completed"`).
5. **Status & Completion (`GET /api/v1/onboarding/status`, `POST /api/v1/onboarding/complete`).**

## 4. User Administration Workflow (`TeamMembersPanel.tsx` + `organizations.py`)

- Owners and admins view members of their active organization only.
- Adding a member validates email syntax, looks up an active registered `UserIdentity`, checks for duplicate membership (`409`), enforces `ADMIN_MANAGEABLE_ROLES`, records `ORG_MEMBER_ADD`, and commits.
- Updating roles enforces non-self modification, admin hierarchy (`admin` cannot touch `owner`/`admin` or assign `owner`/`admin`), and last-owner protection (`lock_org=True`).
- Removing a member revokes access immediately (verified live: removed viewer received `403` on finance invoices right after deletion).

## 5. Role & Permission Matrix (`VALID_MEMBERSHIP_ROLES`)

| Role | Manage Org Members | Assign `owner`/`admin` | Finance Read | Finance Draft / Create | Finance Maker/Checker Approve | Notes |
|---|---|---|---|---|---|---|
| `owner` | Yes (`GET/POST/PATCH/DELETE`) | Yes (non-self) | Yes | Yes | Checker / final (non-self) | Protected against last-owner demotion/removal |
| `admin` | Limited (`member`/`viewer`/`compliance_officer`) | **No (`403`)** | Yes | Yes | Checker / admin (non-self) | Cannot modify/remove `owner` or `admin` |
| `member` | **No (`403`)** | **No (`403`)** | Yes | Operational/Maker | **No (non-self only)** | Standard operator / Maker scope |
| `viewer` | **No (`403`)** | **No (`403`)** | Yes | **No (`403`)** | **No (`403`)** | Read-only across workspace |
| `compliance_officer` | **No (`403`)** | **No (`403`)** | Read/Audit | **No** | Compliance review | Cannot manage org memberships |

*Note: Backend enforces all permissions independently of frontend navigation.*

## 6. Live Staging Tenant Isolation, RBAC & Audit Evidence

Executed against `http://127.0.0.1:3001/api/v1` using 2 disposable synthetic orgs, 2 businesses, and 6 synthetic `.test` users (all cleaned up afterward):

| Check | Exact Result | Status |
|---|---|---|
| Owner A list Org A members (only Org A returned) | `200` (`count=2`) | PASS |
| Cross-tenant Org A -> Org B (`GET/POST/PATCH/DELETE`) | `403 / 403 / 403 / 403` | PASS |
| Admin A add `viewer` & `compliance_officer` | `201 / 201` | PASS |
| Duplicate member add | `409` | PASS |
| Admin A add `owner` / add `admin` | `403 / 403` | PASS |
| Admin A self-escalate to `owner` | `403` | PASS |
| Admin A demote / delete Owner A | `403 / 403` | PASS |
| Unregistered email add (authenticated manager) | `404` | PASS |
| Viewer A (`GET` / `POST` members) | `403 / 403` | PASS |
| Compliance Officer A (`GET` / `POST` members) | `403 / 403` | PASS |
| Admin A update Viewer A -> `member` | `200` | PASS |
| Owner A self-demote / self-remove | `403 / 403` | PASS |
| Owner A remove Viewer A -> post-removal finance read | `200` -> **`403`** | PASS |
| Audit events (`finance_audit_events`, zero secrets) | `ORG_MEMBER_ADD\|2`, `ORG_MEMBER_ROLE_UPDATE\|1`, `ORG_MEMBER_REMOVE\|1` | PASS |
| Cleanup (`DELETE` synthetic rows only) | `2` biz, `2` orgs, `6` users deleted -> exact baseline restored | PASS |

- **Additional check:** `node --test src/components/settings/TeamMembersPanel.test.ts` exited `1` (`ERR_UNKNOWN_FILE_EXTENSION ".ts"` under Node v20 without a TS runner — test runner mismatch, not an app bug; Vitest `60/60` and `tsc --noEmit` `0` passed in WP-38A).

## 7. Remaining Gaps & Priorities

| ID | Sev | Gap | Complexity | Blocks Internal Staging? |
|---|---|---|---|---|
| `WP38C-01` | **P2** | No email-based invitation workflow (`organization_invitations` table, token hash, expiry, resend, revoke) | Medium (requires migration) | No |
| `WP38C-02` | **P2** | No per-org membership `is_active` toggle (only hard delete) | Low (requires migration) | No |
| `WP38C-03` | **P3** | Authenticated manager `POST /members` returns `404` for unregistered email | Low | No |
| `WP38C-04` | **P3** | `TeamMembersPanel.test.ts` is one of the 10 legacy `node:test` `.ts` files requiring a TS loader (`tsx`) | Low | No |

## 8. Final Staging Health & Safety State

- All **6/6** staging containers `healthy` (unchanged digests & `StartedAt`).
- `alembic_version=044_account_recovery`, `users=96`, `organizations=111`, `businesses=113`, `finance_journal_entries=36`, `finance_journal_lines=87`, `finance_opening_balance_batches=0`.
- `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.
- Zero deployments, migrations, financial postings, accounting activation, production access, commits, or pushes.

## 9. Recommended `WP-38D` Scope

1. Selective commit/push authorization for WP-37M compose change + WP-38B fixes + WP-37I–O & WP-38A–C reports.
2. Backend-only staging deploy of the WP-38B dedicated password-reset email template + live Mailpit visual verification.
3. Optional (requires schema-migration authorization): design & add `organization_invitations` table (`WP38C-01`) with hashed single-use invite tokens, expiry, resend, and revoke via Mailpit/SMTP.
