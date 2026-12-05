# NEXUS — Controlled Live Merchant Pilot Readiness Report
**Business Objective:** Safely onboard **1–2 Real Merchant Organizations** (CSV/batch ingestion, zero automated customer messaging, manager-approved retention only)  
**Assessment Date:** 2026-11-18  
**Repository / Branch:** `c:\Users\rizvi\nexus` (`feat/phase1g-watermark-migration-rehearsal`, base HEAD `ec17d1dd44cb5395717dc146f135920c238efef8`)  
**Budget Constraint:** ₹0/month recurring infrastructure (zero AWS/paid provisioning; zero security weakening)  
**Git / Data Status:** `0` files staged, committed, pushed, or deployed; **zero real merchant data ingested; zero fabricated agreements or authorization records.**

**Overall Live Merchant Onboarding Decision: `BLOCKED` (Application Controls Ready for Controlled Pilot; External Legal, Hosting/TLS, Managed KMS, and Off-Site WORM Backup Prerequisites Remain Unmet)**

---

## 1. Completed Requirements Supported by Actual Evidence

- **Two-Organization Hard Cap & Operator-Only Provisioning:** `backend/app/services/auth_service.py` + `backend/app/core/config.py` (`LIVE_PILOT_MODE`, `LIVE_PILOT_MAX_ORGANIZATIONS=2`, `LIVE_PILOT_ALLOW_SELF_SIGNUP=False`). Verified by `test_live_merchant_pilot_readiness.py::test_01` (blocks public signup HTTP 403, provisions Org 1 & Org 2, blocks Org 3 HTTP 403, blocks Org 2 IDOR on Org 1).
- **Persisted Legal Authorization, Atomic Audit Coupling & Pre-Commit Revocation Guard:** `authorization_service.py`, `tenant_certification_policy.py`, `data_gateway_service.py`, `postgres_service.py`. Single-transaction atomic authorization + audit commits verified (`test_phase1k_merchant_ingestion_readiness.py` 27/27, `test_phase1k2_adversarial_verification.py` 10/10).
- **Full-Field Audit Hash Preimage & External HMAC-SHA256 Checkpointing:** `governance_audit_service.py` hashes all envelope fields (`organization_id`, `entity_type`, `entity_id`, `actor_role`, `actor_id`, `timestamp_iso`, `canonical_payload`) and supports `export_signed_checkpoint` / `verify_external_checkpoint`. Verified by `test_02` + `test_phase1k4_compliance_retention_and_audit.py` (14/14).
- **Database-Level Audit Immutability Triggers & Least-Privilege DB Role:** Migration `026_phase1l_live_pilot_hardening.py` + `infra/pilot/initdb/02-pilot-least-privilege.sql`. Single Alembic head verified (`026_phase1l_live_pilot_hardening`); `test_config.py` (10/10) passed. Live PostgreSQL 16 trigger execution is **NOT VERIFIED** yet (local Docker DB offline during this run).
- **Authenticated Backup Encryption at Rest (AES-256-GCM) & Disposable Restore CLI:** `backend/app/core/backup_crypto.py` + `scripts/backup_encrypted_pilot.py`. Verified by `test_03` (round-trip + fail-closed on 1-bit tamper, wrong key, wrong DB binding).
- **Operational Kill-Switches (Connectors, Explicit Pulse Opt-In, Immediate Revocation, DSAR Export/Erasure):** `connectors.py`, `dispatcher.py`, `authorization_service.py`. Verified by `test_04`, `test_05`, `test_pulse_management_intelligence.py` (10/10), `test_auth_security.py` (23/23).
- **Hardened TLS Pilot Deployment & Onboarding Runbook:** `infra/pilot/docker-compose.pilot.yml`, `infra/pilot/nginx.pilot.tls.conf`, `infra/pilot/pilot.env.example`, `docs/runbooks/live_merchant_pilot_onboarding_and_operations.md`. Live boot **NOT VERIFIED** yet pending dedicated pilot host & TLS certs.

*Targeted Verification Totals (2026-11-18):* **99 passed, 0 failed, 0 skipped.** Synthetic/unit tests do NOT prove live merchant readiness.

---

## 2. Remaining Essential Production Blockers

1. **Signed Merchant Legal Agreements & Written Authorizations (`BLOCKED` — External):** Zero signed MSA, DPA, or Written Data-Sharing Authorizations exist for Org 1 or Org 2.
2. **Production KMS Key Custody (`BLOCKED` at ₹0/month for `APP_ENV=production`):** `LocalDevelopmentKMSProvider` rightly fails closed in `APP_ENV=production`; requires Vault/AWS/GCP KMS.
3. **Dedicated Host Custody, OS Disk Encryption & Public CA TLS (`BLOCKED` at ₹0/month):** Personal developer workstation cannot serve real merchant PII/financial data safely.
4. **Off-Site Immutable WORM Backup & Audit-Checkpoint Replication (`BLOCKED` at ₹0/month):** Local encrypted backups sit on the same physical host until replicated off-host.
5. **External Monitoring, Log Shipping & Incident Alerting (`BLOCKED` at ₹0/month).**
6. **Live PostgreSQL 16 Execution of Migration `026`, Least-Privilege Role & Pilot Compose Stack (`NOT VERIFIED`).**

---

## 3. Exact Code, Configuration & Documentation Changes Made

- **Modified Tracked (6):** `backend/app/core/config.py`, `backend/app/services/auth_service.py`, `backend/app/api/v1/endpoints/connectors.py`, `backend/app/analytics/pulse/notifications/dispatcher.py`, `backend/tests/test_config.py`, `backend/tests/test_postgres_integration_phase30.py`.
- **Updated Phase 1K Untracked (2):** `backend/app/services/governance_audit_service.py`, `backend/app/services/authorization_service.py`.
- **New Files (8):** `backend/alembic/versions/026_phase1l_live_pilot_hardening.py`, `backend/app/core/backup_crypto.py`, `scripts/backup_encrypted_pilot.py`, `infra/pilot/initdb/02-pilot-least-privilege.sql`, `infra/pilot/docker-compose.pilot.yml`, `infra/pilot/nginx.pilot.tls.conf`, `infra/pilot/pilot.env.example`, `docs/runbooks/live_merchant_pilot_onboarding_and_operations.md`, `backend/tests/test_live_merchant_pilot_readiness.py`.

---

## 4. Legal & Contractual Documents Still Required From Each Merchant

1. Signed Pilot Participation / MSA.
2. Signed DPA (controller/processor terms, processing scope, no external LLM calls, retention/deletion & DSAR SLAs, <=72h breach notice).
3. Signed Written Data-Sharing & Ingestion Authorization (`authorization_ref`, entity scope, `expires_at`, signatory, DPA PDF SHA-256).
4. Merchant Identity & Domain Ownership Verification + approved user/RBAC roster.
5. Explicit Pulse Recipient Opt-In Register (`OPTED_IN`) if Pulse delivery is requested.

---

## 5. Deployment, Operational & Two-Organization Onboarding Procedures

See full runbook: `docs/runbooks/live_merchant_pilot_onboarding_and_operations.md`. Requires dedicated FDE host, TLS 1.2/1.3 certs, expand-before-code Migration `026`, least-privilege `nexus_pilot_app` role, Redis `requirepass` + fail-closed, production KMS, operator-approved provisioning for Organization 1 then Organization 2 (hard cap 2), cross-org IDOR check, `$0.00` CSV reconciliation, period-close certification, encrypted backup, and off-host checkpoint archiving.

---

## 6. Cost Assessment (₹0/Month Constraint)

Application controls, DB triggers/roles, AES-256-GCM backup crypto, and HMAC checkpoints are ₹0/month. Dedicated host isolation, production KMS/HSM custody, off-site immutable WORM backup storage, and external alerting **cannot safely be met on a ₹0/month single developer workstation** without weakening security—they require either merchant-supplied dedicated hardware/off-host storage or minimal production infrastructure (~₹2,500–₹5,000/month).

---

## 7. Gate-by-Gate Decisions

- Phase 1K Frozen Baseline Preserved: **`READY`**
- Two-Organization Hard Cap & Tenant Isolation (Application): **`READY`**
- Controlled CSV Ingestion, Quarantine, Reconciliation & Watermarks: **`READY`**
- Operational Kill-Switches (HITL, No Auto-Messaging, No Live Connectors, Explicit Pulse Opt-In, Revocation, DSAR): **`READY`**
- Backup Encryption Tooling (`backup_crypto.py` / `backup_encrypted_pilot.py`): **`READY`** *(off-site WORM replication: **`BLOCKED`**)*
- Database-Level Audit Triggers (`026`) & Least-Privilege Role (`02-pilot-least-privilege.sql`) on live PostgreSQL 16: **`NOT VERIFIED`**
- Hardened Pilot Stack (`docker-compose.pilot.yml`, TLS 1.2/1.3, Redis Auth, PG SSL) live boot: **`NOT VERIFIED`**
- Legal Agreements, Signed DPA & Written Authorizations (Org 1 & Org 2): **`BLOCKED`**
- Dedicated Host Custody, Production KMS & Off-Site WORM / Alerting: **`BLOCKED`**
