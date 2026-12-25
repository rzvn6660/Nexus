# WP-38J — Complete Organization Invitation Experience Report

Date: 2026-12-25
Baseline Remote / Staging Commit: `4ce2e5158c7b2dbea9a2d77302902236ad38e4f2`
Final Decision: **`CONDITIONAL PASS`** *(Backend invitation email dispatch, resend/revoke APIs, dedicated NEXUS email template, and frontend invite management + acceptance UI are complete and verified (`57/57` backend pytest, Ruff `0`, live Mailpit SMTP round-trip `PASS`, `60/60` Vitest, `tsc` `0`, Vite build `0`); **not yet applied to staging (`044_account_recovery`) or browser-tested live against `045`** per strict WP-38J no-migration/no-deploy restrictions.)*

> **Strict Restrictions Honored:** Zero staging migrations, zero deployments, zero restarts, zero commits/pushes, zero production changes, zero financial postings, zero accounting activation, and zero scheduler/LLM activation. Password-reset email behavior (`purpose == "password_reset"`) was **not modified**.

## 1. Implementation Summary

### Backend
- **`backend/app/analytics/pulse/notifications/email.py`:**
  - Added dedicated `organization_invitation` branch (`MIMEMultipart("alternative")` HTML + plain-text).
  - Subject: `"You're invited to join <org_name> on NEXUS"`.
  - Includes NEXUS branding, organization name, inviter name, offered role, 7-day expiry notice, `"Accept Invitation"` button + plain fallback URL, HTML-escaping (`html.escape`) on all dynamic fields, and zero `"NEXUS Pulse"` wording.
  - Password-reset and Pulse report email templates untouched.
- **`backend/app/api/v1/endpoints/organizations.py`:**
  - Added `_send_invitation_email(...)` (reuses `EmailNotificationAdapter` + `NotificationPayload`, `try/except` prevents SMTP failures from breaking invitation integrity or leaking raw tokens; supports injectable `_invitation_email_sink` for tests).
  - Added shared `_issue_and_dispatch_invitation(...)` helper used by both `POST /{org_id}/invitations` and new `POST /{org_id}/invitations/{invitation_id}/resend`.
  - `POST /{org_id}/invitations/{invitation_id}/resend` revokes the previous token, creates a fresh SHA-256 hashed 7-day token, audits `ORG_INVITATION_RESENT`, enforces `owner`/`admin` + `ADMIN_MANAGEABLE_ROLES`, rejects accepted invites (`409`), and dispatches the new email.

### Frontend
- **`frontend/src/services/organizations.ts`:** Added `OrganizationInvitation` type and `listInvitations`, `createInvitation`, `resendInvitation`, `revokeInvitation`, `acceptInvitation` API methods.
- **`frontend/src/components/settings/TeamMembersPanel.tsx`:** Added **Invite Member by Email** form (role selector filtered by `owner`/`admin`), plus **Invitations** table showing email, role, status badge (`pending`/`accepted`/`expired`/`revoked`), expiry date, and `Resend` / `Revoke` controls.
- **`frontend/src/pages/AcceptInvitationPage.tsx` & `frontend/src/App.tsx`:** Added `/accept-invitation` route in both unauthenticated and authenticated flows. Immediately strips `?token=` from the browser URL/history via `window.history.replaceState` (storing in `sessionStorage` while signing in/signing up), calls `POST /api/v1/organizations/invitations/accept`, verifies matching email on backend, and displays clear success/error feedback.

## 2. Test & Verification Results

| Check | Exact Result | Status |
|---|---|---|
| Ruff (`email.py`, `organizations.py`, `test_wp38h_invitations_and_export.py`) | **`All checks passed!`** (`RUFF_FINAL_EXIT=0`, 1 import-sort auto-fixed) | PASS |
| Backend pytest (`test_wp38h_invitations_and_export.py`, `test_wp37_account_recovery.py`, `test_r0_finance_authorization_and_identity.py`, `test_data_gateway.py`, `test_pulse_management_intelligence.py`) | **`57 passed, 0 failed`** (`27.64s`, `PYTEST_EXIT=0`) | PASS |
| Live Mailpit invitation email check (`127.0.0.1:1025` -> `8025` -> deleted) | **`LIVE_MAILPIT_INVITE_TEMPLATE=PASS \| CLEANED=True`** (`Subject`, `Accept Invitation`, org/inviter/role/expiry, zero Pulse text) | PASS |
| Frontend Vitest (`npm test`) | **`10/10` files, `60/60` tests passed** (`VITEST_EXIT=0`) | PASS |
| TypeScript (`npx tsc --noEmit`) | **`0` errors** (`TSC_EXIT=0`) | PASS |
| Production build (`npm run build`) | **PASS** (`vite v6.4.6`, `2180` modules, `index-CockiBMM.js`, `BUILD_EXIT=0`) | PASS |
| Staging safety check | `alembic=044_account_recovery`, `users=96`, `orgs=111`, `journals=36`, `6/6` healthy | PASS |

### Security Controls Verified
- Hash-only DB token storage (`SHA-256`), raw token omitted from API responses and logs.
- Resend invalidates prior pending token (old token rejected `400`, new token accepted `200`).
- Expired, revoked, and replayed tokens rejected (`400`); wrong-email acceptance rejected (`403`).
- Cross-tenant and Viewer list/create/resend/revoke denied (`403`).
- Admin cannot invite/resend `owner` or `admin` (`403`).
- Duplicate existing member rejected (`409`); unregistered email accepted identically (zero user enumeration).
- SMTP failure does not raise or corrupt invitation record (`201`, `status=pending`).
- HTML-escaped org name, inviter name, role, expiry, and accept URL.

## 3. Remaining Gaps & Release Requirements

- **Live Playwright UI test & screenshots of `/settings` invitations & `/accept-invitation`:** Not yet captured against live staging because staging remains at migration `044_account_recovery` (no migration/deploy authorized in WP-38J).
- **Release sequence (requires explicit authorization):**
  1. Selective commit & push of WP-38H/I/J files (including `045_organization_invitations.py` & frontend files).
  2. Fresh encrypted staging backup + `pre-wp38j` backend/frontend rollback tags.
  3. Apply migration `045_organization_invitations` as `nexus_migrator`.
  4. Rebuild & deploy **both** `nexus_backend_staging` and `nexus_frontend_staging`.
  5. Run live end-to-end Playwright email-to-acceptance UAT with Mailpit screenshots.
