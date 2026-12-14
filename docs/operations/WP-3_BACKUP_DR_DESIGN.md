# NEXUS WP-3 — Off-Site Backup Replication & Disaster-Recovery Design

**Status:** Design Proposal (Read-Only Discovery Complete; Implementation Not Yet Authorized)  
**Baseline:** `main` @ `af77f422752d64c0b9b3df7307996d93c54c8572` | Alembic `041_finance_ws1_fx_tax_accruals`

---

## 1. Current-State Findings (Phase 1 Discovery)

### 1.1 Existing Backup & Encryption Workflow
- **Encrypted Pilot/Staging Path (`scripts/backup_encrypted_pilot.py`, `backend/app/core/backup_crypto.py`):**
  - Captures PostgreSQL custom-format dump (`pg_dump -F c`) inside the database container into a host `tempfile.TemporaryDirectory()`.
  - Encrypts using `AES-256-GCM` (`NXBKENC1` 8-byte magic header + canonical JSON AAD binding `backup_id`, `database_name`, `created_at`, `sha256_plaintext` + 12-byte CSPRNG nonce + ciphertext + 16-byte GCM tag) via `NEXUS_BACKUP_ENCRYPTION_KEY` (32-byte Base64 key).
  - Overwrites/deletes the plaintext temp dump, optionally exports HMAC-SHA256–signed `GovernanceAuditEvent` checkpoints, and writes `.manifest.json` with `"offsite_worm_status": "LOCAL_ONLY_REQUIRES_EXTERNAL_REPLICATION"`.
- **Coordinated Unencrypted Path (`scripts/backup_nexus_coordinated.sh`, `backend/app/core/backup.py`, `scripts/backup_local.ps1`):**
  - Produces coordinated DB dump + tenant files `.tar.gz` + `.sha256` sidecars, enforces local retention (`enforce_retention`: `retention_days=14`, `min_retained_sets=7`), and sends failure alerts via Sentry / `BACKUP_ALERT_WEBHOOK_URL`.
- **Key Management & Escrow:**
  - Local staging key is protected via Windows DPAPI `CurrentUser` (`%LOCALAPPDATA%\NexusSecrets\staging_backup_key.dpapi`, `262` bytes).
  - Independent off-machine key escrow was established in WP-2B via `age v1.4.0` passphrase encryption (`staging_backup_key.age`, `226` bytes, SHA256 `32CF5E976A26BA6B8E5CF8C47AC8DB3FB4BF7694ECD1165AA43C930A792D38EF`) stored in restricted Google Drive `NEXUS-Disaster-Recovery` (`RECOVERY_MATCH` verified).
- **Locations & Verified Restore Evidence:**
  - Encrypted backups reside locally under `backups/` (e.g., `backups/staging_pre_7a8c398/nexus_pilot_20261208_124935.dump.enc`, `2,035,089` bytes, SHA256 `98c21061d13efb3fcc2583e9af3d999cdec81b2971ea1a45e55e9e59839b7ae3`).
  - `backup_encrypted_pilot.py verify-restore` enforces `nexus_disposable_restore_*` target naming, verifies GCM tag + plaintext SHA-256, and runs `pg_restore` into a disposable database.

### 1.2 Identified Disaster-Recovery Gaps
1. **Single-Host Risk (`LOCAL_ONLY_REQUIRES_EXTERNAL_REPLICATION`):** `.dump.enc` archives exist only on the local host disk; no automated off-site upload exists and no cloud storage SDK (`boto3`, `azure-storage-blob`, `google-cloud-storage`) is installed in `backend/requirements*.txt`.
2. **Tenant File Coverage Gap:** `backup_encrypted_pilot.py` encrypts PostgreSQL dumps only and does not include `/app/data/tenants` uploaded files in the `.enc` bundle.
3. **No Encrypted Retention / WORM Immutability:** `enforce_retention` in `app/core/backup.py` applies only to unencrypted `CoordinatedBackupSet`s, not `.dump.enc` archives, and lacks immutable Object Lock.
4. **No Automated Off-Site Verification or Alerting:** No remote size/checksum verification or replication-failure alerting exists for `.dump.enc` uploads.

---

## 2. Off-Site Storage Evaluation & Recommendation (Phase 2)

| Criterion | Cloudflare R2 (**Primary**) | AWS S3 / S3-Compatible (**Fallback**) | Azure Blob Storage | Google Drive *(Escrow Only)* |
|---|---|---|---|---|
| **Encryption in Transit & Rest** | TLS 1.2/1.3 + SSE-R2 + client AES-256-GCM | TLS 1.2/1.3 + SSE-S3/KMS + client AES-256-GCM | TLS 1.2/1.3 + SSE + client AES-256-GCM | TLS + Google-managed; no S3-style KMS |
| **Private Access & Scoped Creds** | Bucket-scoped S3 API tokens (write-only vs read-only) | Fine-grained IAM policies & STS | SAS / Entra RBAC | OAuth user/service account; coarse folder ACLs |
| **Versioning & Deletion Protection** | Object versioning + bucket/object retention locks | Versioning + S3 Object Lock (Compliance/Governance WORM) | Immutable Blob policies (WORM) + versioning | Trash/revision history only; no true WORM |
| **Lifecycle & Retention** | Native S3-compatible lifecycle rules | Mature S3 Lifecycle policies | Native lifecycle management | Manual / custom scripts |
| **Estimated Cost (10 GB / 100 GB)** | ~\$0.15/mo (10 GB) / ~\$1.50/mo (100 GB); **\$0 egress** | ~\$0.23/mo (10 GB) / ~\$2.30/mo (100 GB) + ~\$0.09/GB egress | ~\$0.18–\$0.21/mo (10 GB) / ~\$1.80–\$2.10/mo (100 GB) + egress | Included in operator Workspace; no usage SLA |
| **Automation & SaaS Readiness** | S3 API (`boto3`), multi-tenant prefix isolation | Industry standard S3 API (`boto3`), mature WORM | Azure SDK, enterprise compliance | Fragile OAuth refresh/rate limits |
| **Cross-Machine Recovery** | High (S3 CLI/SDK + `age` key) | High (S3 CLI/SDK + `age` key) | High (AzCopy/SDK + `age` key) | Manual browser or OAuth |

- **Primary Recommendation: Cloudflare R2** (with client-side `NXBKENC1` AES-256-GCM encryption before upload) — zero egress fees make weekly automated off-site restore drills essentially free while remaining 100% S3-API compatible (`boto3`).
- **Fallback Recommendation: AWS S3 (with S3 Object Lock in Governance/Compliance mode)** — drop-in `boto3` endpoint swap if strict regulatory Compliance-mode WORM or AWS KMS envelope integration is required.
- **Google Drive Role:** Retained strictly for off-machine manual key escrow (`staging_backup_key.age` in `NEXUS-Disaster-Recovery`), never as primary automated database backup storage.

---

## 3. Target Off-Site Backup & Recovery Architecture (Phase 3)

```mermaid
flowchart LR
    PG["PostgreSQL 16 + Tenant Files"] -->|"pg_dump -F c + tar.gz"| TMP["Host Ephemeral Temp"]
    TMP -->|"AES-256-GCM (NXBKENC1) + SHA-256"| ENC["Encrypted Bundle (.enc) + Manifest (.json)"]
    KEY["NEXUS_BACKUP_ENCRYPTION_KEY (DPAPI local / age off-machine)"] -.->|"In-memory key load"| ENC
    ENC -->|"boto3 TLS PutObject (Write-Only Token)"| R2["Cloudflare R2 (Primary) / AWS S3 (Fallback)"]
    R2 -->|"HeadObject size + ETag/SHA-256 verify"| VER["Replication Verifier & Alerting"]
    R2 -->|"Separate Machine + age -d key + Read-Only Token"| DR["Disposable Restore Drill (nexus_disposable_restore_*)"]
```

### Core Architectural Properties
1. **Consistent Snapshot & Bundle:** Capture `pg_dump -F c` (and optional tenant files `.tar.gz` manifest-linked) in ephemeral temp space, zeroing/unlinking plaintext immediately after encryption.
2. **Pre-Transfer Encryption & Integrity:** Encrypt locally with `NXBKENC1` AES-256-GCM and record both `plaintext_sha256` and `ciphertext_sha256` plus `alembic_version` in `.manifest.json`.
3. **Encrypted-Only Off-Site Transfer:** Upload only `.dump.enc` (and `.files.tar.gz.enc` + `.manifest.json`) over TLS using a **write-only** scoped R2/S3 token (uploader cannot delete or overwrite existing immutable objects).
4. **Remote Verification:** Execute `HeadObject` (and optional range/ETag or SHA-256 metadata check `x-amz-meta-sha256`) immediately after upload; emit `send_backup_alert()` (Sentry / webhook) on any mismatch or failure.
5. **Credential Separation & Portable Recovery:** Keep `NEXUS_BACKUP_ENCRYPTION_KEY` (`age` escrow + passphrase) strictly separate from R2/S3 storage credentials so a clean replacement Windows/Linux machine can download from R2/S3, unwrap the key with `age -d`, and run `verify-restore` without touching the original Windows DPAPI profile.

---

## 4. Disaster-Recovery Requirements & Targets (Phase 4)

*(Targets below are proposed operational objectives requiring owner sign-off; only local `2.0 MB` restore timing has been measured to date.)*

| Parameter | Internal Company Target (Proposed) | Public SaaS Target (Proposed) | Notes / Measured Baseline |
|---|---|---|---|
| **RPO (Recovery Point Objective)** | `<= 24 hours` (daily automated encrypted backup + off-site sync) | `<= 1 hour`–`4 hours` (frequent snapshots / WAL archiving) | Measured: manual on-demand only today |
| **RTO (Recovery Time Objective)** | `<= 2 hours` (provision DB + download + decrypt + `pg_restore`) | `<= 30 minutes` | Measured: `2.0 MB` local decrypt + restore `< 30s` |
| **Retention & Deletion Protection** | `14` daily + `4` weekly + `3` monthly; minimum `7` local sets; R2/S3 retention lock `>= 14` days | `30` daily + `12` weekly + `12` monthly; S3 Object Lock Compliance/Governance | Existing local `enforce_retention`: `14d`, min `7` sets |
| **Restore Validation** | Automated weekly disposable restore drill on staging/clean host | Automated daily disposable restore drill + row-count/checksum gates | `verify-restore` already implemented |
| **Corruption & Failure Handling** | Fail-closed GCM tag + SHA-256 mismatch abort; retry 3x with backoff; Sentry/webhook alert | Same + dead-man's-switch alert if no verified upload within `RPO + 1h` | `app.core.backup.send_backup_alert` exists |
| **Key Rotation & Access Control** | Annual or post-incident key rotation (preserve old key until oldest retained backup expires); separate write-only backup vs read-only restore tokens | KMS-backed envelope keys + RBAC dual-control for production restore | `age` escrow verified (`RECOVERY_MATCH`) |

---

## 5. Estimated Operating Costs

- **Assumptions:** Current compressed staging dump is `~2 MB` (`~20 MB` including manifests/files); projected Year-1 internal DB + tenant files `< 10 GB` total retained across 30 versions; future multi-tenant SaaS scenario `100 GB` total retained.
- **Cloudflare R2 (Primary):** `~$0.15/month` (10 GB) to `~$1.50/month` (100 GB); `~$0.00` egress for weekly restore drills; Class A/B API ops within free tier (`1M` Class A / `10M` Class B monthly).
- **AWS S3 (Fallback):** `~$0.23/month` (10 GB) to `~$2.30/month` (100 GB) + `~$0.09/GB` egress on restore drills.

---

## 6. Phased Implementation Plan, Risks & Acceptance Criteria

### Implementation Phases (Not Yet Authorized)
- **WP-3A (Off-Site Uploader & Verifier):** Add `boto3` dependency (requires explicit permission per `AGENTS.md`), implement S3/R2 off-site replication + `HeadObject`/SHA-256 verification + `alembic_version` manifest field in `backup_encrypted_pilot.py`, and add encrypted retention pruning (preserving `>= 7` sets and never pruning without verified remote copy).
- **WP-3B (Tenant File Encryption + Automated Restore Drill):** Extend encrypted bundle to cover `/app/data/tenants` and schedule automated non-destructive `verify-restore` drills.
- **WP-3C (SaaS Hardening):** Enable S3/R2 Object Lock (WORM), dead-man's-switch alerting, and KMS key-rotation workflow.

### Risks & Unresolved Decisions
1. **Owner Approval Needed:** Confirm Cloudflare R2 vs AWS S3, RPO (`24h` vs `4h`), RTO (`2h`), and `boto3` dependency addition.
2. **Secret Provisioning:** R2/S3 credentials must be provisioned outside Git (`staging.env` / secrets manager), with separate write-only and read-only scopes.
3. **Tenant Files Scope:** Confirm whether `/app/data/tenants` must be included in WP-3A or WP-3B.

### Acceptance Criteria (For Future WP-3 Implementation)
- Encrypted `.dump.enc` uploaded to R2/S3 with `offsite_worm_status` updated to verified remote status.
- Remote `HeadObject` size and SHA-256 metadata match local manifest.
- Clean-machine recovery test (using `age` escrow + read-only R2/S3 token, without original DPAPI profile) decrypts and passes `verify-restore` into `nexus_disposable_restore_*`.
- Simulated upload failure triggers `send_backup_alert` without deleting prior backups.
