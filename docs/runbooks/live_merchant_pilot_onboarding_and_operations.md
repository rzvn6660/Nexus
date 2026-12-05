# NEXUS — Controlled Live Merchant Pilot Onboarding & Operations Runbook
**Scope:** Maximum **2 Authorized Real Merchant Organizations** (Organization 1 & Organization 2)  
**Ingestion Mode:** Controlled Historical CSV/Excel Batch Exports Only (`LIVE_PILOT_ALLOW_PRODUCTION_CONNECTORS=false`)  
**Messaging Policy:** Zero Automatic Customer-Facing Communication; Explicit `OPTED_IN` Approval Required for Pulse Management Delivery

---

## 1. Mandatory Pre-Onboarding Legal & Contractual Documents (Per Organization)

**ZERO real merchant data may be uploaded, stored, or ingested until ALL five documents are signed by an authorized merchant signatory and archived outside the application database:**

1. **Executed Pilot Master Services / Pilot Participation Agreement (MSA / Pilot Agreement)**
   - Legal entity name, corporate registration/tax ID, governing law, pilot duration, liability & confidentiality clauses.
2. **Executed Data Processing Agreement (DPA)**
   - Data Controller (Merchant) vs Data Processor (NEXUS) obligations.
   - Explicit list of permitted processing purposes (deterministic financial analytics, customer cadence/retention diagnostics, internal executive Pulse reporting — **strictly excluding** automated customer outreach and third-party LLM training).
   - Data categories & scope (order transactions, line items, catalog SKUs, customer identifiers/emails — **no** payment card PANs/CVVs, government IDs, or health data).
   - Subprocessor disclosure (local PostgreSQL 16 + Redis 7 only; `LLM_ALLOW_EXTERNAL_CALLS=false`).
   - Retention schedule (active pilot + statutory audit/authorization retention) and post-termination deletion/return SLA.
   - Data Subject Access / Erasure Request (DSAR) handling SLA & breach notification window (e.g., <= 72 hours).
3. **Signed Written Data-Sharing & Ingestion Authorization**
   - Unique non-placeholder reference ID (e.g., `AUTH-<ORG>-PILOT-2026-01`).
   - Named merchant business workspace(s) and explicit entity scope (`["Sale", "Customer", "Product"]`).
   - Explicit effective date and **mandatory expiration date** (`expires_at`).
   - Named authorized merchant signatory + SHA-256 hash of the signed PDF archived as `dpa_evidence_hash`.
4. **Merchant Identity & Tenant Ownership Verification Record**
   - Verified corporate email domain ownership (SPF/DKIM or signed confirmation from corporate executive email) and confirmed list of authorized users + RBAC roles (`owner`, `compliance_officer`, `analyst`, `member`).
5. **Explicit Pulse Recipient Opt-In Register (Optional — Only If Pulse Delivery Is Requested)**
   - Written opt-in for each internal manager destination (`EMAIL` / `TELEGRAM` / `WHATSAPP`), persisted in `pulse_recipient_preferences` with `opt_status='OPTED_IN'`.

---

## 2. Hardened Pilot Deployment Pre-Flight

1. Provision dedicated host with OS full-disk encryption (LUKS / BitLocker / FileVault), firewall restricting inbound ports to HTTPS (`443`/`8443`) only, and valid TLS 1.2/1.3 certificates (`PILOT_TLS_CERTS_DIR` and `PILOT_PG_CERTS_DIR`).
2. Populate secrets from CSPRNG following `infra/pilot/pilot.env.example` (never reuse staging/dev secrets).
3. Configure production KMS (`KMS_PROVIDER=vault|aws|gcp`; `LocalDevelopmentKMSProvider` fails closed in `APP_ENV=production`).
4. Run migrations in **expand-before-code order** using the admin role (`nexus_pilot_admin`):
   ```bash
   alembic upgrade head  # Must reach 036_persistent_import_approval_nonces
   ```
5. Apply least-privilege runtime PostgreSQL privileges:
   ```bash
   psql -U nexus_pilot_admin -d nexus_pilot_db \
     -v app_password="'<PILOT_DB_APP_PASSWORD>'" \
     -f infra/pilot/initdb/02-pilot-least-privilege.sql
   ```
6. Verify `governance_audit_events` and `decision_audit_events` triggers reject direct SQL `UPDATE`/`DELETE`, and start `infra/pilot/docker-compose.pilot.yml`.
7. Confirm `/api/health/ready` returns `200`, Redis fail-closed is active on both API and scheduler, `/docs` returns `404`, and `LIVE_PILOT_MODE=true` with `LIVE_PILOT_MAX_ORGANIZATIONS=2`.

---

## 3. Secure Onboarding Procedure: Organization 1 & Organization 2

Repeat Steps 3.1–3.7 independently for **Organization 1**, verify isolation, then repeat for **Organization 2**. Attempting to provision a 3rd active organization is automatically rejected (`HTTP 403`) by `AuthService.signup`.

### 3.1 Operator-Approved Organization Provisioning
- Provision the organization via `AuthService.signup(..., operator_approved=True)` (public self-signup is disabled in `LIVE_PILOT_MODE`).
- Assign the merchant's verified compliance signatory the `compliance_officer` or `owner` role inside their own `organization_id` ONLY. Never share user identities across Organization 1 and Organization 2.

### 3.2 Authorization Record Creation & Independent Verification
1. Create the authorization record in `PENDING_VERIFICATION` state via `MerchantAuthorizationService.create_authorization(...)` referencing the signed `authorization_ref`, `agreement_dpa_ref`, `scope`, and `expires_at`.
2. Verify the signed DPA PDF checksum (`sha256sum`) and promote the record to `ACTIVE` via `MerchantAuthorizationService.verify_authorization(..., dpa_evidence_hash=<sha256>)`.
3. Confirm `AUTH_CREATED` and `AUTH_VERIFIED` were atomically recorded in `governance_audit_events` and `GovernanceAuditService.verify_audit_chain(...)` returns `is_valid=True`.

### 3.3 Controlled Historical CSV Batch Ingestion
1. Pre-register known merchant `Customer` and `Product` catalog exports first (if available) so transactions bind cleanly to real customer codes without manufacturing history.
2. Upload the historical `Sale` CSV export via `POST /api/v1/gateway/upload` (enforces 50 MB cap, MIME/magic-byte check, UTF-8/CP1252 encoding validation, path sanitization, SHA-256 content fingerprinting).
3. Inspect preview & schema mapping (`GET /api/v1/gateway/datasets/{id}/preview`).
4. Ingest with `written_authorization_ref` supplied in `column_overrides`:
   - Unresolved / missing customer identifiers are **strictly quarantined** by default (zero silent anonymous assignment).
   - Duplicate datasets / order numbers are handled idempotently (zero double-counting).
   - Any malformed row triggers full PostgreSQL atomic rollback with persisted JSONB diagnostics.
   - Mid-flight authorization revocation aborts pre-commit with atomic rollback.

### 3.4 Reconciliation, Watermark & Period-Close Certification
1. Reconcile ingested database order count and gross/net totals against the merchant's source export control totals (`\$0.00` discrepancy required before advancing).
2. Confirm ingestion watermark starts in provisional `SOURCE_COMPLETENESS_UNVERIFIED` state (blocking actionable retention recommendations).
3. Only after merchant confirms full period-close boundary completeness, record authoritative period-close certification (`SOURCE_COMPLETENESS_VERIFIED` / `PERIOD_CLOSE_CERTIFIED`).

### 3.5 Intelligence, HITL Retention & Pulse Controls
- Retention recommendations require explicit human manager approval (`DecisionMemoryService.record_human_review`) and produce **zero** automated customer messages.
- Before any Pulse report delivery, explicitly register each approved internal manager in `pulse_recipient_preferences` with `opt_status='OPTED_IN'`. Unregistered recipients are blocked automatically in `LIVE_PILOT_MODE`.

### 3.6 Cross-Organization Isolation Check (After Onboarding Org 2)
- Confirm an Org 2 JWT attempting to access Org 1's `X-Business-ID`, datasets, authorizations, audit history, intelligence runs, or Pulse reports receives `HTTP 403`.

### 3.7 External Audit Checkpoint & Encrypted Backup
- Run encrypted backup & checkpoint export:
  ```bash
  python scripts/backup_encrypted_pilot.py backup --container nexus_postgres_pilot --db nexus_pilot_db --user nexus_pilot_admin
  ```
- Copy the `.dump.enc` archive and `.manifest.json` (containing HMAC-signed audit checkpoints) to independent off-host / read-only storage, and run a disposable restore drill (`verify-restore`).

---

## 4. Revocation, DSAR & Incident Response Procedures

- **Immediate Access Revocation:** Run `MerchantAuthorizationService.revoke_organization_pilot_access(db, business_id, actor, reason)` to atomically revoke all authorizations, deactivate organization user accounts, and log `PILOT_ACCESS_REVOKED`, followed by Redis JWT revocation for any active tokens.
- **Workspace Offboarding (Retaining Statutory Evidence):** Run `MerchantAuthorizationService.soft_delete_business_and_retain_evidence(...)`. `ON DELETE RESTRICT` blocks accidental hard deletion; soft-deleted workspaces are excluded from API context, ingestion, and all background schedulers while retaining authorization & audit evidence.
- **Data Subject Access / Erasure Request (DSAR):**
  - Export: `MerchantAuthorizationService.export_customer_dsar_package(db, business_id, customer_code, actor, request_ref)` (logs `DSAR_EXPORT`).
  - Erasure: `MerchantAuthorizationService.erase_customer_pii_for_dsar(db, business_id, customer_code, actor, request_ref)` scrubs PII (`name`, `email`, `city`, `customer_code` → `ANON_ERASED_<hash>`) while preserving reconciled financial totals and excluding the erased record from retention cadence scoring (logs `DSAR_ERASURE`).
- **Security Incident / Tamper Alert:**
  1. Run `GovernanceAuditService.verify_audit_chain` AND `GovernanceAuditService.verify_external_checkpoint` against the latest off-host archived checkpoint.
  2. Revoke affected organization access and rotate `AUTH_JWT_SECRET`, DB credentials, Redis password, and KMS keys.
  3. Notify affected merchant Data Controller per DPA breach-notification SLA (<= 72 hours) with full audit timeline.
