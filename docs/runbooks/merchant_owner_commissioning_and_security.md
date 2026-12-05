# NEXUS — Merchant Owner Commissioning & Security Operations Runbook

**Document Version:** 2.0.0 (Phase 8 Final Security Corrections, Cryptographic Hardening & Owner Commissioning)  
**Classification:** Confidential — Owner-Operated Infrastructure  
**Target Platform:** Local-First Workstation (Windows 11 / Windows Server / Linux / macOS)  
**Operating Cost:** ₹0.00 / month (Zero cloud dependencies, zero external APIs)  

---

## 1. Operational Context & Architecture Philosophy

NEXUS is designed as an owner-operated, local-first business and financial intelligence platform. It runs completely on local host resources (`127.0.0.1`), ensuring total data sovereignty, zero cloud subscription costs, and complete operational privacy.

### Core Architecture Invariants:
1. **₹0 / Month Operating Budget:** No paid cloud subscriptions, no AWS dependencies, and no per-transaction fees.
2. **Local Loopback Isolation:** All services listen strictly on `127.0.0.1`. No external transmission of merchant data to third-party endpoints or cloud LLMs.
3. **Strict Non-Autonomous Operation:** No automatic financial commits, payments, tax filings, or data imports. Every mutating transaction requires explicit human authorization and cryptographic approval.
4. **Synthetic Data Policy:** All development, QA, and rehearsals use synthetic fixtures exclusively. Real commercial merchant data is **strictly NOT AUTHORIZED** until the owner completes formal commissioning.
5. **Ledger Immutability (ADR-028/029/030):** Once an accounting journal entry is posted, it cannot be modified or deleted. Direct SQL updates, deletions, or batch rollbacks referencing posted journals are blocked at both database and service layers.

---

## 2. Workstation & Host Device Protections (Windows 11 / Local-First)

Because NEXUS operates on a single-tenant owner workstation, physical and host-level security form the perimeter defense:

### 2.1 BitLocker Full-Disk Encryption
- **Requirement:** Enable BitLocker Drive Encryption (AES-XTS 256-bit or 128-bit) on the operating system drive (C:) and any auxiliary data volumes.
- **Verification:** In PowerShell (Administrator), run:
  ```powershell
  Get-BitLockerVolume -MountPoint C: | Select-Object -Property MountPoint, VolumeStatus, EncryptionMethod, ProtectionStatus
  ```
- **Recovery Key Management:** Export the 48-digit BitLocker recovery password immediately upon enabling. Store it in a secure physical location (e.g., encrypted USB drive in a fireproof safe or secure password vault) distinct from the host machine.

### 2.2 Workstation Access & Screen Lock Policy
- **Authentication:** Use Windows Hello (PIN or biometric authentication) with minimum 8-digit complexity. Disable automatic login without credentials.
- **Inactivity Timeout:** Configure screensaver / display timeout to lock workstation automatically after **5 minutes** of inactivity.
- **Manual Lock:** Train operator to press `Win + L` whenever stepping away from the workstation console.

### 2.3 Network & Local Firewall Isolation
- **Windows Defender Firewall:** Ensure local firewall blocks all incoming connections from external subnets to PostgreSQL (port 5432) and the FastAPI backend (port 8000).
- **Loopback Enforcement:** Services must bind exclusively to `127.0.0.1` (never `0.0.0.0`). Confirm with:
  ```powershell
  Get-NetTCPConnection -LocalPort 5432, 8000 | Select-Object -Property LocalAddress, LocalPort, State
  ```

---

## 3. Cryptographic Owner Approval & Persistent Replay Defense

In Phase 8, cryptographic owner approval is backed by PostgreSQL persistence (Migration 036), eliminating in-memory replay vulnerabilities:

```
+-----------------------------------------------------------------------------------------+
|                                1. VALIDATION PREVIEW                                    |
|  Merchant file staged -> Reconciliation preview computed -> Hashes generated            |
+-----------------------------------------------------------------------------------------+
                                           |
                                           v
+-----------------------------------------------------------------------------------------+
|                            2. CHALLENGE GENERATION                                      |
|  Server generates canonical JSON payload binding:                                       |
|  - batch_id, business_id, organization_id, owner_user_id                                |
|  - source_sha256, target_domain, rows_valid, financial_total                            |
|  - mapping_hash = SHA256(canonical JSON of column_mapping)                             |
|  - preview_hash = SHA256(canonical JSON of preview reconciliation metrics)              |
|  - nonce = CSPRNG UUID4 hex, expires_at = UTC now + 900s                                |
|  - challenge_digest = SHA256(canonical JSON of payload)                                 |
|  Persisted immediately into PostgreSQL batch.authorization_record (Restart Resilient)   |
+-----------------------------------------------------------------------------------------+
                                           |
                                           v
+-----------------------------------------------------------------------------------------+
|                             3. OWNER CLIENT SIGNING                                     |
|  Owner reviews preview -> Signs using RFC 5869 HKDF-derived tenant key:                 |
|  - tenant_key = HKDF-SHA256(salt="nexus:tenant:{org}:{biz}:v{ver}", info="...", 32)    |
|  - signature_hex = HMAC-SHA256(tenant_key, challenge_digest)                            |
+-----------------------------------------------------------------------------------------+
                                           |
                                           v
+-----------------------------------------------------------------------------------------+
|                        4. TRANSACTIONAL COMMIT & ATTESTATION                            |
|  Atomic Transaction (Row-Locked with with_for_update):                                  |
|  1. Verify challenge fields match active database batch state                           |
|  2. Verify mapping_hash and preview_hash are identical to database hashes               |
|  3. Verify expires_at > current UTC timestamp                                           |
|  4. Query PostgreSQL merchant_import_approval_nonces table: check nonce is unconsumed    |
|  5. Constant-time verification: hmac.compare_digest(expected_sig, signature_hex)        |
|  6. Insert consumed nonce into merchant_import_approval_nonces (DB UNIQUE constraint)   |
|  7. Track created_entity_ids vs updated_entity_snapshots for rollback safety            |
|  8. Commit -> Registers immutable Lineage record via LineageProvenanceService           |
+-----------------------------------------------------------------------------------------+
```

### 3.1 Persistent Replay Protection Invariant
- **PostgreSQL Unique Constraint:** The `merchant_import_approval_nonces` table enforces `UNIQUE (nonce)`. Even if multiple application workers process identical approval tokens concurrently, PostgreSQL atomic uniqueness prevents duplicate execution.
- **Restart Survival:** Consumed nonces survive complete application restarts. Active challenges survive restarts because they are stored inside `batch.authorization_record`.

---

## 4. Key Management, Fail-Closed Security & Rotation

### 4.1 Root Secret Loading Priority
The `SigningKeyManager` loads root secret material using strict fail-closed priority:
1. Environment variable: `NEXUS_OWNER_SIGNING_KEY` (base64-encoded or raw 32+ bytes).
2. Keyfile path: `NEXUS_OWNER_SIGNING_KEY_FILE` (must have restricted POSIX permissions `0600`/`0400` or Windows user-only ACLs).
3. Application setting: `settings.SECRET_KEY`.

### 4.2 Fail-Closed Validation
The root secret is rejected immediately if:
- It is missing or empty.
- It contains forbidden placeholder markers (`change-me`, `insecure`, `placeholder`, `default`, `example`, etc.).
- Its decoded length is less than 32 bytes (256 bits).
- It exhibits low entropy (fewer than 8 distinct bytes).

### 4.3 Tenant Key Derivation (RFC 5869 HKDF-SHA256)
Individual tenant workspace keys are cryptographically isolated using RFC 5869 HKDF:
- **Salt:** `nexus:tenant:{organization_id}:{business_id}:v{key_version}`
- **Info:** `b"nexus_merchant_import_owner_authorization_v1"`
- **Output:** 256-bit cryptographically independent tenant key.

### 4.4 Key Rotation Procedure
To rotate tenant approval signing keys:
1. Increment the `key_version` parameter (e.g., from `1` to `2`).
2. New approvals are signed and verified exclusively against the `v2` derived key.
3. Prior tokens signed with `v1` keys fail verification immediately, providing instantaneous invalidation of compromised credentials without database migration.

---

## 5. Rollback Integrity & Invariant Safeguards

Rollback is a controlled reversal operation that must preserve ledger integrity and merchant history:

1. **Selective Entity Reversal:**
   - **Created Entities:** Records created during import (`created_entity_ids`) are safely deleted.
   - **Pre-Existing Entities:** Pre-existing records updated during import (`updated_entity_snapshots`) are **NEVER deleted**. Their pre-import attribute values (e.g., name, prices, costs, segments) are restored to their exact pre-import state.
2. **Customer Dependency Guard:**
   - Queries `Sale` table for transactions referencing newly created customers.
   - **BLOCKS** rollback with `ValueError` if dependent sales exist.
3. **Product Dependency Guard:**
   - Queries `SaleItem` table for sale lines referencing newly created products.
   - **BLOCKS** rollback with `ValueError` if dependent sale lines exist.
4. **Closed Period Guard:**
   - Checks `AccountingPeriod` boundaries for sales in the batch.
   - **BLOCKS** rollback with `ValueError` if transactions fall into closed periods.
5. **Ledger Immutability Guard:**
   - Queries `JournalEntry` table for posted entries referencing `source_type="MERCHANT_IMPORT"`.
   - **BLOCKS** rollback with `ValueError` if immutable posted journal entries exist.
6. **Audit Lineage:**
   - Every executed rollback automatically creates a `FinanceDataLineage` record with entity type `MERCHANT_DATA_IMPORT_ROLLBACK`.

---

## 6. Authenticated Encrypted Backup & Disaster Recovery Drill

NEXUS implements zero-cost authenticated encryption at rest using AES-256-GCM via `app.core.backup_crypto`.

### 6.1 Format Specification (`.dump.enc`)
- Magic Header: 8 bytes (`b"NXBKENC1"`)
- AAD Length: 4 bytes big-endian uint32
- AAD JSON: Canonical JSON binding `backup_id`, `database_name`, `created_at`, `plaintext_sha256`
- Nonce: 12 bytes CSPRNG
- Payload: AES-256-GCM ciphertext + 16-byte authentication tag

### 6.2 Key Management for Backups
- **Storage:** Store `NEXUS_BACKUP_ENCRYPTION_KEY` in an offline hardware USB or secure password manager completely separate from the database machine.
- **Fail-Closed Behavior:** Missing keys, wrong keys (`InvalidTag`), and tampered files fail closed immediately without writing corrupted data.

### 6.3 Backup Generation Command

Before initiating backup, load the provisioned master backup key into the PowerShell session:
```powershell
$env:NEXUS_BACKUP_ENCRYPTION_KEY = "<persisted-256-bit-key>"
```

**Standard Root Stack (`docker-compose.yml` — Primary Workstation Target):**
```powershell
python scripts/backup_encrypted_pilot.py backup --container nexus_postgres --db nexus_db --user nexus_user --output-dir backups/local
```

**Zero-Cost Local Stack (`docker-compose.local.yml` — Alternative Configuration):**
```powershell
python scripts/backup_encrypted_pilot.py backup --container nexus_postgres_local --db nexus_staging_db --user nexus_staging_user --output-dir backups/local
```

After backup completes, clear the key from session memory:
```powershell
Remove-Item env:NEXUS_BACKUP_ENCRYPTION_KEY
```

Backup output produces an authenticated ciphertext archive with extension `.dump.enc` and a companion `.manifest.json`.

### 6.4 Disaster Recovery Drill & Decryption Verification

Restore verification performs an authenticated decrypt and loads the schema and data into a temporary disposable database to verify archive integrity. It **never** restores into or overwrites the operational database (`nexus_db` or `nexus_staging_db`).

**Standard Root Stack (`docker-compose.yml`):**
```powershell
python scripts/backup_encrypted_pilot.py verify-restore --archive backups/local/<backup_file>.dump.enc --container nexus_postgres --user nexus_user
```

**Zero-Cost Local Stack (`docker-compose.local.yml`):**
```powershell
python scripts/backup_encrypted_pilot.py verify-restore --archive backups/local/<backup_file>.dump.enc --container nexus_postgres_local --user nexus_staging_user
```

**Disposable Database Lifecycle & Safety:**
- **Automatic Target Generation:** The script automatically creates a disposable database named `nexus_disposable_restore_<timestamp>` for the drill. Do not supply `--target-db` unless a specific documented reason requires it.
- **Naming Guardrail:** Any custom `--target-db` must satisfy the strict prefix guardrail `nexus_disposable_restore_`.
- **Automatic Cleanup:** The temporary disposable database is automatically dropped immediately after verification completes, unless `--keep-disposable` is explicitly passed.

### 6.5 Protected Database Restore Guard
The system enforces strict code guards (`PROTECTED_DB_NAMES`) that fail closed if any automated restore script targets protected databases:
- `nexus_staging_db`
- `nexus_disposable_trial_db`
- `nexus_db`
- `nexus_prod` / `nexus_production`
- `nexus_pilot_db`
Restore drills must strictly target designated disposable rehearsal databases prefixed with `nexus_disposable_restore_`.

---

## 7. Pre-Commissioning Owner Signoff Checklist

Before authorizing the first live commercial merchant import, the owner must complete this verification checklist:

- [ ] **Workstation BitLocker:** Confirm BitLocker Drive Encryption is active on drive C: and recovery key is safely stored offline.
- [ ] **Screen Lock Policy:** Workstation screen lock timeout configured to ≤ 5 minutes of inactivity; `Win + L` habit verified.
- [ ] **Host Loopback Isolation:** Confirm NEXUS binds strictly to `127.0.0.1` and inbound ports 5432 and 8000 are blocked by firewall.
- [ ] **Owner Signing Key Configured:** Generate a secure random 256-bit key and set `NEXUS_OWNER_SIGNING_KEY` (rejects default/placeholder keys).
- [ ] **Backup Encryption Key Secured:** Generate `NEXUS_BACKUP_ENCRYPTION_KEY` and store it in an offline password manager.
- [ ] **Protected Databases Intact:** Confirm `nexus_staging_db` and `nexus_disposable_trial_db` are operational and 100% untouched.
- [ ] **Automated Test Verification:**
  - **Scoped Core Acceptance Gate (114 tests):** Run the core financial ledger, subledger, intelligence, governance, unified BI, and security acceptance suites:
    ```powershell
    backend\.venv\Scripts\pytest.exe `
      backend/tests/test_finance_phase4a_core_ledger.py `
      backend/tests/test_finance_phase4a_verification_gate.py `
      backend/tests/test_finance_phase4b_acceptance_gate.py `
      backend/tests/test_finance_phase4b_operational_accounting.py `
      backend/tests/test_finance_phase4c_intelligence.py `
      backend/tests/test_phase4c_acceptance_independent.py `
      backend/tests/test_finance_phase4d_governance.py `
      backend/tests/test_sec01_finance_bi_auth.py `
      backend/tests/test_phase5_unified_bi.py `
      backend/tests/test_phase8_adversarial_security.py
    ```
    *Note: The 114-test acceptance gate represents the verified core accounting, intelligence, and security boundary from Phase 4A–4D, Phase 5, and Phase 8 focused validation, including the relevant security suites. Do not claim a fresh combined execution unless explicitly run.*
  - **Companion Security & Ingestion Suites:** Additional specialized suites are maintained separately:
    - SEC-02 Tenant Context Isolation (`backend/tests/test_sec02_tenant_context_isolation.py`, 19 tests).
    - Phase 1K Compliance & Ingestion Readiness (`backend/tests/test_phase1k_merchant_ingestion_readiness.py`, `backend/tests/test_phase1k2_adversarial_verification.py`, `backend/tests/test_phase1k4_compliance_retention_and_audit.py`, 52 tests).
  - **Full Platform Test Inventory (2,191 collected tests):** Running `pytest --collect-only` discovers 2,191 tests across 178 test files in `backend/tests`. Collection confirms test inventory discoverability and syntax validity across the entire repository; collection alone does not establish execution pass status.
- [ ] **PostgreSQL 16 Migration Rehearsal:** Run `run_phase8_acceptance_postgresql_verification.py`: migration 036, persistent nonces, and rollback integrity 100% verified.
- [ ] **Pyrefly Typecheck (Scoped Verification):** Run Pyrefly static analysis across the scoped analytical and readiness modules using the project venv binary:
  ```powershell
  & "backend\.venv\Scripts\pyrefly.exe" check `
    backend/app/analytics/analyst/skills/customer.py `
    backend/app/analytics/analyst/skills/discovery.py `
    backend/app/analytics/analyst/orchestrator.py `
    backend/app/analytics/analyst/skills/retention.py `
    backend/tests/test_end_to_end_production_readiness_phase1.py
  ```
  Confirm output reports `INFO 0 errors`.  
  *Clarification:* Scoped zero-error verification confirms type safety across the validated analytical and readiness modules. It does not establish repository-wide zero errors; a full-project run (`pyrefly check`) currently reports 105 errors across legacy/broader modules.
- [ ] **Frontend TypeScript Typecheck:** Confirm `npm run type-check --prefix frontend` completes with exit code 0.
- [ ] **Frontend Production Build:** Confirm `npm run build --prefix frontend` completes with exit code 0.
- [ ] **Explicit Human Approval Understanding:** Owner acknowledges that NEXUS will never import or commit data autonomously. Every merchant import requires explicit review of the financial reconciliation preview and cryptographic challenge signing.
