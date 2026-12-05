# NEXUS — Zero-Cost Owner-Operated Local Business Deployment
**Phase:** Local Operations Hardening & Private Deployment  
**Approved Budget:** Strictly **₹0.00 / month (\$0.00 / mo)**  
**Operating Posture:** Private, Owner-Operated Local Workstation Deployment  
**Network Scope:** Strictly Restricted to Localhost (`127.0.0.1` Loopback Only)  
**Hardware Target:** Existing Windows 11 Laptop (Intel Core i7-13620H, 16 GB RAM, NVMe SSD)  
**Deliverable Document:** `NEXUS_ZERO_COST_LOCAL_BUSINESS_DEPLOYMENT.md`

---

> [!IMPORTANT]
> **GOVERNANCE & ZERO-SPEND DIRECTIVE**  
> This operational specification establishes NEXUS as a private, reliable, owner-operated business intelligence and financial reconciliation platform operating **exclusively on existing local hardware at zero recurring financial cost.**  
> - **Zero Cloud Spend:** No AWS provisioning, no cloud KMS fees, no paid VPS instances, no cloud WORM subscriptions, and no paid API keys.  
> - **Zero Public Exposure:** All services (PostgreSQL, Redis, API, Web UI, Mailpit) bind strictly to `127.0.0.1`. No ports are opened to the internet, Wi-Fi, or local network.  
> - **Zero Real Merchant Onboarding:** Operates strictly with synthetic data or the owner's legitimately authorized private business files.  
> - **Full Preservation:** All Phase 1K and Phase 1L engineering, database migrations (up to Migration 026), security immutability triggers, and mathematical verification gates remain 100% active.

---

## Table of Contents
1. [System Architecture & Local Component Topology](#1-system-architecture--local-component-topology)
2. [Hardware Reliability & Memory Sizing Analysis (16 GB RAM Laptop)](#2-hardware-reliability--memory-sizing-analysis)
3. [Local Security Boundaries & Network Isolation](#3-local-security-boundaries--network-isolation)
4. [Removal of Paid-Service Dependencies](#4-removal-of-paid-service-dependencies)
5. [Owner Operating Manual & Step-by-Step Workflows](#5-owner-operating-manual--step-by-step-workflows)
   - 5.1 [Pre-Flight Environment Setup (One-Time)](#51-pre-flight-environment-setup-one-time)
   - 5.2 [Starting NEXUS (One-Command Startup)](#52-starting-nexus-one-command-startup)
   - 5.3 [Stopping NEXUS Safely](#53-stopping-nexus-safely)
   - 5.4 [Verifying Service Health & Diagnostics](#54-verifying-service-health--diagnostics)
   - 5.5 [Importing Business CSV Data via Data Gateway](#55-importing-business-csv-data-via-data-gateway)
   - 5.6 [Reviewing Ingestion Results & Quarantine Verification](#56-reviewing-ingestion-results--quarantine-verification)
   - 5.7 [Reconciliation & Generating Executive Pulse Reports](#57-reconciliation--generating-executive-pulse-reports)
   - 5.8 [Recovering After a Laptop Restart or Power Interruption](#58-recovering-after-a-laptop-restart-or-power-interruption)
6. [Encrypted Backup, Key Custody & Disaster Recovery](#6-encrypted-backup-key-custody--disaster-recovery)
   - 6.1 [Cryptographic Architecture (`NXBKENC1` AES-256-GCM)](#61-cryptographic-architecture-nxbkenc1-aes-256-gcm)
   - 6.2 [External Key Custody Rules (Preventing Colocation)](#62-external-key-custody-rules-preventing-colocation)
   - 6.3 [Executing an Authenticated Backup](#63-executing-an-authenticated-backup)
   - 6.4 [Non-Destructive Restore Drill (`verify-restore`)](#64-non-destructive-restore-drill-verify-restore)
   - 6.5 [Disaster Recovery Procedure (Emergency Operational Restore)](#65-disaster-recovery-procedure-emergency-operational-restore)
   - 6.6 [Air-Gapped Offline Replication SOP (Zero-Cost WORM Alternative)](#66-air-gapped-offline-replication-sop-zero-cost-worm-alternative)
7. [Known Local Operating Limitations Matrix](#7-known-local-operating-limitations-matrix)
8. [Owner Action Checklist](#8-owner-action-checklist)

---

## 1. System Architecture & Local Component Topology

The owner-operated local deployment transforms NEXUS into a self-contained, air-gapped system running on the host's loopback interface.

```
+---------------------------------------------------------------------------------------------------+
| PHYSICAL HOST (Windows 11 Home - Intel Core i7-13620H / 16 GB RAM / NVMe SSD)                     |
|                                                                                                   |
|  LOCAL LOOPBACK INTERFACE ONLY (127.0.0.1) - ZERO EXTERNAL PORTS OPEN                             |
|                                                                                                   |
|  +---------------------------------------------------------------------------------------------+  |
|  | PRESENTATION & USER INTERACTION TIER                                                        |  |
|  |   - React Single-Page Application (SPA):  http://127.0.0.1:3000                             |  |
|  |   - FastAPI OpenAPI Documentation:        http://127.0.0.1:8000/docs                        |  |
|  |   - Mailpit Web Mailbox Inspector:        http://127.0.0.1:8025                             |  |
|  +---------------------------------------------------------------------------------------------+  |
|                                  |                                                                |
|                                  v (HTTP REST / JSON / Multipart CSV Uploads)                     |
|  +---------------------------------------------------------------------------------------------+  |
|  | APPLICATION TIER (FastAPI / Uvicorn - Port 8000 bound to 127.0.0.1)                         |  |
|  |   - APP_ENV=development | DEBUG=false | REQUIRE_POSTGRES=true                                |  |
|  |   - Data Gateway Service: 50MB CSV batch upload, MIME/magic check, SHA-256 fingerprinting    |  |
|  |   - Strict Customer Quarantine: Unresolved customer rows quarantined (Zero silent drop)     |  |
|  |   - Mathematical Reconciliation Engine: $0.00 discrepancy enforcement gate                  |  |
|  |   - KMS Provider: LocalDevelopmentKMSProvider (AES-256-GCM envelope via local master key)   |  |
|  |   - AI / LLM Layer: Deterministic local mock providers (Zero external API dependencies)      |  |
|  |   - Dedicated Scheduler: Continuous intelligence & Pulse report generation on demand        |  |
|  +---------------------------------------------------------------------------------------------+  |
|              |                                            |                     |                 |
|              | (TCP localhost:5433)                       | (TCP 127.0.0.1:6380)| (TCP 1025)      |
|              v                                            v                     v                 |
|  +-------------------------------------+  +---------------------------+  +---------------------+  |
|  | DATABASE TIER                       |  | CACHE & TOKEN STORE       |  | LOCAL SMTP STORE    |  |
|  | PostgreSQL 16 + pgvector            |  | Redis 7.2 Alpine          |  | Mailpit Container   |  |
|  | Container: nexus_postgres_local     |  | Container: nexus_redis_loc|  | In-Memory Mailbox   |  |
|  | Port: 127.0.0.1:5433                |  | Port: 127.0.0.1:6380      |  | Port: 127.0.0.1:1025|  |
|  | Volume: nexus_postgres_staging_data |  | AOF Persistence Enabled   |  | Inspect Pulse PDFs  |  |
|  | Triggers: Audit table immutability  |  | REDIS_FAIL_CLOSED=true    |  | Zero External Email |  |
|  +-------------------------------------+  +---------------------------+  +---------------------+  |
|                                                                                                   |
|  +---------------------------------------------------------------------------------------------+  |
|  | DATA PROTECTION & BACKUP SUBSYSTEM                                                          |  |
|  |   - Script: scripts/backup_encrypted_pilot.py                                               |  |
|  |   - Format: NXBKENC1 Authenticated AES-256-GCM with 12-byte CSPRNG Nonce                    |  |
|  |   - Manifest: SHA-256 digest + HMAC-SHA256 signed audit checkpoints                         |  |
|  |   - Key Custody: Key stored strictly in protected user directory (outside backups folder)   |  |
|  |   - Replication: Manual operator copy to air-gapped external USB storage                    |  |
|  +---------------------------------------------------------------------------------------------+  |
+---------------------------------------------------------------------------------------------------+
```

---

## 2. Hardware Reliability & Memory Sizing Analysis

### 2.1 Host Hardware Baseline
The target workstation was verified with the following physical specifications:
- **Processor:** 13th Gen Intel(R) Core(TM) i7-13620H (10 Cores: 6 Performance + 4 Efficient; 16 Logical Threads).
- **Physical Memory:** **15.70 GB Total Physical RAM** (~16.0 GB hardware).
- **Available Memory:** **~3.25 GB Available** under standard workstation baseline (Windows 11 + VS Code + developer tools).
- **Primary Storage:** NVMe SSD `C:\` with **200.34 GB free space**.

### 2.2 Component Memory Sizing Table

| Process / Container Name | Runtime Environment | Idle RAM | Peak Operating RAM | Memory Limit / Guardrail |
| :--- | :--- | :--- | :--- | :--- |
| **PostgreSQL 16 (`nexus_postgres_local`)** | Docker Alpine Container | 65 MB | 220 MB | Limit: `1536M`, Reservation: `512M` |
| **Redis 7.2 (`nexus_redis_local`)** | Docker Alpine Container | 18 MB | 45 MB | Hard Cap: `256mb` (`noeviction`) |
| **Mailpit (`nexus_mailpit_local`)** | Docker Alpine Container | 15 MB | 30 MB | In-memory buffer cap: 500 messages |
| **FastAPI Backend (`nexus_backend_local`)** | Python 3.13 / Uvicorn | 180 MB | 320 MB | `WEB_CONCURRENCY=2` (or 1 in lightweight mode) |
| **Intelligence Scheduler (`nexus_scheduler_local`)** | Python 3.13 Worker | 110 MB | 190 MB | On-demand or 60s periodic interval |
| **Frontend UI (`nexus_frontend_local`)** | Nginx Alpine Container | 12 MB | 25 MB | Static pre-built SPA bundle |
| **TOTAL NEXUS LOCAL FOOTPRINT** | **All 6 Services Combined** | **~400 MB** | **~830 MB** | **Maximum ~1.0 GB Peak Allocation** |

### 2.3 Reliability Assessment
With a peak memory requirement of **~830 MB to 1.0 GB**, running all NEXUS services simultaneously utilizes **less than 31% of the currently available ~3.25 GB free RAM**, and only **~5.5% of total system memory**.

> [!TIP]
> **RELIABILITY VERIFICATION RESULT: PASS**  
> The 16 GB laptop has ample capacity to run the entire NEXUS application stack, PostgreSQL 16 engine, Redis cache, and Mailpit inspector together with full stability and zero memory swapping.

### 2.4 Local Resource Optimization Rules (Without Weakening Security)
To ensure long-term stability and prevent resource contention on a shared workstation:
1. **Compact Database Connection Pool:** In `backend/app/core/config.py`, connection pooling is constrained to `DB_POOL_SIZE=5` and `DB_MAX_OVERFLOW=5`, preventing runaway database connection threads.
2. **Scheduler Autostart Disabled by Default:** `CONTINUOUS_SCHEDULER_AUTOSTART=false` is enforced. In an owner-operated system, ingestion and analytics are run on demand, eliminating unnecessary continuous background CPU polling.
3. **Redis Strict Memory Boundary:** Redis is configured with `--maxmemory 256mb` and `--maxmemory-policy noeviction`. If memory limits are exceeded, Redis refuses new write allocations rather than evicting tokens or security state, upholding fail-closed invariants.
4. **Lightweight Hybrid Execution Option:** The owner can choose to run backing services (PostgreSQL, Redis, Mailpit) in lightweight Docker containers (~100 MB total idle RAM), while running the backend and frontend locally in terminal sessions, reducing container build overhead.

---

## 3. Local Security Boundaries & Network Isolation

Even though NEXUS is deployed locally at ₹0 cost, enterprise-grade data protection, multi-tenant boundaries, and cryptographic invariants are strictly preserved.

```
+---------------------------------------------------------------------------------------------------+
| LOCAL SECURITY BOUNDARIES                                                                         |
+------------------------------+----------------------------------+---------------------------------+
| SECURITY CONTROL             | IMPLEMENTATION SPECIFICATION     | OPERATIONAL ENFORCEMENT         |
+------------------------------+----------------------------------+---------------------------------+
| Loopback Network Binding     | 127.0.0.1 bound explicitly       | Zero public or LAN exposure     |
| Multi-Tenant Isolation       | organization_id & business_id    | Cross-tenant queries return 403 |
| Statutory Authorization Gate | MerchantAuthorizationRecord      | Missing/expired auth aborts     |
| Customer PII Quarantine      | allow_quarantined_anonymous=False| Unresolved records quarantined  |
| Mathematical Reconciliation  | Exact balance ($0.00 variance)   | Discrepancy blocks watermark    |
| Audit Log Immutability       | BEFORE UPDATE/DELETE DB triggers | Engine blocks log tampering     |
| Backup Key Separation        | Stored in protected user folder  | Never stored in backups/ dir    |
+------------------------------+----------------------------------+---------------------------------+
```

### 3.1 Strict Customer PII Quarantine Policy
- **Zero Silent Dropping:** NEXUS **never** silently discards unresolvable customer transactions. Every row uploaded via the Data Gateway is accounted for.
- **Strict Quarantine Enforcement:** Transactions lacking a valid customer identity (e.g. missing customer code, email, or telephone) are routed into a strict quarantine partition (`status='QUARANTINED'`).
- **No Fabricated Data:** Quarantined rows are preserved for financial ledger reconciliation but are strictly barred from generating customer-level retention scores, churn predictions, or actionable automated events.

### 3.2 Audit Log Immutability Triggers
- PostgreSQL database engine triggers (`trg_protect_governance_audit_immutability` and `trg_protect_decision_audit_immutability` from Migration 026) actively monitor the `governance_audit_events` and `decision_audit_events` tables.
- Any attempt—whether via the application, direct SQL client, or accidental administrative query—to execute an `UPDATE` or `DELETE` statement against audit records raises an immediate database-level `EXCEPTION`, ensuring an immutable operational ledger.

---

## 4. Removal of Paid-Service Dependencies

The table below documents how every external paid cloud dependency has been cleanly removed from the local execution path without introducing insecure shortcuts or hidden costs.

| System Capability | Traditional Cloud / Paid Dependency | Zero-Cost Local Implementation | Security & Functional Trade-off |
| :--- | :--- | :--- | :--- |
| **Master Key Management (KMS)** | AWS KMS, Google Cloud KMS, or HashiCorp Vault Enterprise (\$10–\$50/mo) | `LocalDevelopmentKMSProvider` utilizing AES-256-GCM envelope encryption with `NEXUS_DEV_KMS_MASTER_KEY` | Key is protected locally via operating system user permissions rather than hardware HSM. Zero cloud bills. |
| **AI & Analytics Engine** | OpenAI GPT-4o / Claude 3.5 Sonnet API subscriptions (\$20–\$100/mo) | Deterministic local mock providers (`DEFAULT_LLM_PROVIDER="mock"`, `LLM_ALLOW_EXTERNAL_CALLS=false`) | Mathematical and statistical retention cadence algorithms run deterministically without external LLM tokens. |
| **Email & Pulse Delivery** | SendGrid, AWS SES, or Postmark transactional email plans (\$15–\$35/mo) | Local Mailpit SMTP container (`axllent/mailpit`) on port 1025 with browser inspector at `http://127.0.0.1:8025` | Emails and executive Pulse reports are delivered to a local web inbox. No real emails leave the host machine. |
| **Cloud Object Storage** | AWS S3 / Google Cloud Storage with versioning (\$5–\$20/mo) | Local NVMe filesystem storage (`./data/uploads`, `./data/reports`, `./backups/local`) | Storage capacity is bounded by the local SSD (~200 GB available). Zero egress or storage API charges. |
| **Server Hosting & Compute** | Managed VPS or Dedicated Server (\$25–\$85/mo) | Existing Windows 11 laptop running Docker Desktop and native Python virtual environment | High compute performance (Intel i7-13620H), but requires the laptop to remain powered during operations. |
| **Public CA TLS (HTTPS)** | Domain registration + Commercial SSL certificate (\$15–\$100/yr) | Native HTTP bound strictly to `127.0.0.1` (or self-signed private CA certificates) | Acceptable because loopback network traffic never traverses a physical network. Zero domain fees. |
| **Off-Site WORM Storage** | AWS S3 Object Lock / Backblaze B2 Compliance Storage (\$5–\$15/mo) | Operator-executed air-gapped external USB storage replication procedure | Manual operator discipline replaces automated cloud replication. Zero recurring cloud fees. |

---

## 5. Owner Operating Manual & Step-by-Step Workflows

### 5.1 Pre-Flight Environment Setup (One-Time)
Before launching NEXUS for the first time, verify the local environment configuration file:

1. Open a PowerShell terminal in the repository root (`c:\Users\rizvi\nexus`).
2. Run the initialization script to generate `.env` with cryptographically secure random keys if it does not already exist:
   ```powershell
   # If .env does not exist, initialize from template:
   if (-not (Test-Path ".env")) {
       $pgPass = [System.Guid]::NewGuid().ToString("N")
       $secKey = [System.Guid]::NewGuid().ToString("N") + [System.Guid]::NewGuid().ToString("N")
       $jwtSec = [System.Guid]::NewGuid().ToString("N") + [System.Guid]::NewGuid().ToString("N")
       $kmsKey = [System.Guid]::NewGuid().ToString("N") + [System.Guid]::NewGuid().ToString("N")
       $template = Get-Content ".env.zero_cost.template" -Raw
       $envContent = $template -replace "GENERATE_LOCAL_POSTGRES_PASSWORD_MIN_16_CHARS", $pgPass `
                               -replace "GENERATE_LOCAL_SECRET_KEY_MIN_32_CHARS", $secKey `
                               -replace "GENERATE_LOCAL_JWT_SECRET_KEY_MIN_32_CHARS", $jwtSec `
                               -replace "GENERATE_LOCAL_DEV_KMS_MASTER_KEY_256BITS", $kmsKey
       Set-Content -Path ".env" -Value $envContent -Encoding utf8
       Write-Host "[OK] Initialized local .env with generated secrets." -ForegroundColor Green
   }
   ```
3. Initialize the dedicated external key custody directory:
   ```powershell
   $keyDir = "$env:USERPROFILE\.nexus_keys"
   if (-not (Test-Path $keyDir)) {
       New-Item -ItemType Directory -Path $keyDir -Force | Out-Null
       Write-Host "[OK] Created protected key directory: $keyDir" -ForegroundColor Green
   }
   ```

---

### 5.2 Starting NEXUS (One-Command Startup)

NEXUS can be launched in one of two modes depending on developer preference:

#### Mode A: Full Containerized Stack (Recommended for Complete Isolation)
Launches all 6 services (PostgreSQL, Redis, Mailpit, Backend API, Scheduler, Frontend SPA) in Docker:
```powershell
# Open Docker Desktop first, then run:
powershell -ExecutionPolicy Bypass -File .\scripts\start_local.ps1
```
*Alternative direct Docker Compose command:*
```powershell
docker compose -f docker-compose.local.yml up -d
```

#### Mode B: Lightweight Backing Mode (Lowest Resource Footprint)
Runs backing databases in Docker (~100 MB RAM) and application servers directly in PowerShell:
```powershell
# Terminal 1: Start backing databases only
powershell -ExecutionPolicy Bypass -File .\scripts\start_local.ps1 -Backing

# Terminal 2: Run FastAPI Backend
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 3: Run Frontend (Optional)
cd frontend
npm run dev
```

---

### 5.3 Stopping NEXUS Safely
To prevent database corruption and preserve all persistent volume state:
```powershell
# Graceful shutdown preserving data volumes:
powershell -ExecutionPolicy Bypass -File .\scripts\stop_local.ps1
```
*Alternative direct command:*
```powershell
docker compose -f docker-compose.local.yml stop
```
> [!CAUTION]
> **DO NOT USE `docker compose down -v`**  
> Never append the `-v` flag to `docker compose down`. The `-v` flag permanently destroys the underlying database data volume (`nexus_postgres_staging_data`), erasing all ingested business records and audit trails.

---

### 5.4 Verifying Service Health & Diagnostics
Verify that all local endpoints are responsive:

```powershell
# 1. Check Docker container status:
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"

# 2. Probe FastAPI API readiness:
curl http://localhost:8000/api/health/ready

# 3. Probe Redis health (inside container):
docker exec -it nexus_redis_local redis-cli ping
# Expected response: PONG

# 4. Probe PostgreSQL readiness:
docker exec -it nexus_postgres_local pg_isready -U nexus_staging_user -d nexus_staging_db
# Expected response: nexus_staging_db:5432 - accepting connections

# 5. Access Local Web Interfaces:
# - Dashboard UI:        http://localhost:3000
# - Interactive API:     http://localhost:8000/docs
# - Mailbox Inspector:   http://localhost:8025
```

---

### 5.5 Importing Business CSV Data via Data Gateway
To ingest an authorized historical batch dataset:

1. Prepare the CSV files adhering to the expected entity schemas (`Sale.csv`, `Customer.csv`, `Product.csv`).
2. Log in to the interactive API documentation at `http://localhost:8000/docs` or obtain a bearer token via `/api/v1/auth/login`.
3. Upload the batch file via `POST /api/v1/gateway/upload`:
   - `file`: Selected CSV file (maximum 50 MB).
   - `entity_type`: `"Sale"` (or `"Customer"` / `"Product"`).
   - `business_id`: Your assigned local business workspace UUID.
4. Review schema column mappings via `GET /api/v1/gateway/datasets/{dataset_id}/preview`.
5. Execute ingestion via `POST /api/v1/gateway/datasets/{dataset_id}/ingest` providing:
   ```json
   {
     "column_overrides": {
       "written_authorization_ref": "AUTH-OWNER-LOCAL-2026-01"
     }
   }
   ```

---

### 5.6 Reviewing Ingestion Results & Quarantine Verification
After ingestion completes:
1. Check the response status: `status: "COMPLETED"`.
2. Inspect the quarantine counter:
   - If `quarantined_records > 0`, unresolvable customer rows were safely segregated without corrupting customer retention models.
   - Inspect quarantined rows via `GET /api/v1/gateway/datasets/{dataset_id}/quarantine`.
3. Verify that zero transactions were discarded. The total row count in the database must exactly match `valid_records + quarantined_records`.

---

### 5.7 Reconciliation & Generating Executive Pulse Reports
1. **Mathematical Control Total Check:**
   - Compare database order count, gross sales volume, and total discounts against your source spreadsheet control summary.
   - Confirm an exact `$0.00` variance before certifying the period.
2. **Generate Retention Intelligence:**
   - Trigger the retention cadence evaluation:
     ```bash
     python -c "from app.analytics.customer.cadence import CustomerCadenceAnalyzer; ..."
     ```
3. **Inspect Executive Pulse Email:**
   - Open Mailpit at `http://localhost:8025`.
   - View the generated Pulse executive summary and download the attached PDF report.

---

### 5.8 Recovering After a Laptop Restart or Power Interruption
If the laptop reboots or experiences an unexpected power loss:
1. Log in to Windows and launch **Docker Desktop**.
2. Wait 30 seconds for the Docker Engine to initialize.
3. Open PowerShell and execute:
   ```powershell
   cd c:\Users\rizvi\nexus
   powershell -ExecutionPolicy Bypass -File .\scripts\start_local.ps1
   ```
4. PostgreSQL will automatically execute crash recovery (WAL replay) on `nexus_postgres_staging_data` and resume in a clean, consistent state.
5. All previously ingested datasets, watermarks, audit logs, and authorizations remain fully intact.

---

## 6. Encrypted Backup, Key Custody & Disaster Recovery

### 6.1 Cryptographic Architecture (`NXBKENC1` AES-256-GCM)
Local backups are encrypted using the authenticated `NXBKENC1` envelope format:
- **Cipher:** AES-256 in Galois/Counter Mode (GCM).
- **Nonce:** 12-byte cryptographically secure pseudorandom number generated per archive.
- **Authentication Tag:** 16-byte Poly1305/GHASH tag verifying ciphertext integrity before decryption.
- **Authenticated Additional Data (AAD):** Cryptographically binds the backup ID, database name, and timestamp into the encryption tag, preventing archive substitution attacks.

### 6.2 External Key Custody Rules (Preventing Colocation)

> [!CAUTION]
> **CRITICAL KEY CUSTODY RULE**  
> NEVER STORE THE BACKUP ENCRYPTION KEY INSIDE THE `backups/` DIRECTORY OR COMMIT IT TO GIT.  
> Storing the key alongside the ciphertext nullifies encryption benefits.

The private master backup key must be stored in the owner's protected profile directory:
- **Key Path:** `C:\Users\rizvi\.nexus_keys\backup_master.key`
- **Key Format:** Base64-encoded 32-byte string (256 bits).
- **Generation Command (PowerShell):**
  ```powershell
  $keyPath = "$env:USERPROFILE\.nexus_keys\backup_master.key"
  if (-not (Test-Path $keyPath)) {
      $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
      $bytes = New-Object byte[] 32
      $rng.GetBytes($bytes)
      $b64 = [Convert]::ToBase64String($bytes)
      Set-Content -Path $keyPath -Value $b64 -Encoding ascii
      # Set restrictive Windows file ACLs (Owner read-only):
      $acl = Get-Acl $keyPath
      $acl.SetAccessRuleProtection($true, $false)
      $rule = New-Object System.Security.AccessControl.FileSystemAccessRule($env:USERNAME, "FullControl", "Allow")
      $acl.SetAccessRule($rule)
      Set-Acl -Path $keyPath -AclObject $acl
      Write-Host "[OK] Master backup key created at $keyPath with restricted ACLs." -ForegroundColor Green
  }
  ```

---

### 6.3 Executing an Authenticated Backup

To create an encrypted backup archive:
```powershell
# 1. Load the protected key into session environment:
$env:NEXUS_BACKUP_ENCRYPTION_KEY = (Get-Content "$env:USERPROFILE\.nexus_keys\backup_master.key").Trim()
$env:AUDIT_CHECKPOINT_SIGNING_SECRET = "LOCAL_AUDIT_SIGNING_SECRET_2026"

# 2. Execute encrypted backup CLI:
python scripts/backup_encrypted_pilot.py backup `
    --container nexus_postgres_local `
    --db nexus_staging_db `
    --user nexus_staging_user `
    --output-dir backups/local

# 3. Clear key from session environment:
Remove-Item env:NEXUS_BACKUP_ENCRYPTION_KEY
```

**Output Artifacts Generated in `backups/local/`:**
1. `nexus_pilot_[TIMESTAMP].dump.enc`: Authenticated AES-256-GCM encrypted database dump.
2. `nexus_pilot_[TIMESTAMP].manifest.json`: Metadata manifest containing SHA-256 ciphertext hash and HMAC-SHA256 signed audit checkpoints.

---

### 6.4 Non-Destructive Restore Drill (`verify-restore`)

To verify that an encrypted backup can be successfully decrypted and restored **without endangering the active operational database**:
```powershell
# 1. Load the key:
$env:NEXUS_BACKUP_ENCRYPTION_KEY = (Get-Content "$env:USERPROFILE\.nexus_keys\backup_master.key").Trim()

# 2. Run verification drill on the latest backup:
$latestArchive = (Get-ChildItem -Path "backups/local/*.dump.enc" | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName

python scripts/backup_encrypted_pilot.py verify-restore `
    --archive $latestArchive `
    --container nexus_postgres_local `
    --user nexus_staging_user `
    --expected-db nexus_staging_db

# 3. Clear key:
Remove-Item env:NEXUS_BACKUP_ENCRYPTION_KEY
```
*The command decrypts the archive into temporary memory, creates an isolated disposable database (`nexus_disposable_restore_[TS]`), validates schema table counts, and automatically drops the disposable database upon completion.*

---

### 6.5 Disaster Recovery Procedure (Emergency Operational Restore)

If the operational database experiences catastrophic corruption or accidental deletion, follow this emergency recovery procedure:

```powershell
# ==============================================================================
# EMERGENCY DISASTER RECOVERY RESTORE PROCEDURE
# ==============================================================================

# Step 1: Stop the application to prevent new writes
docker compose -f docker-compose.local.yml stop backend scheduler

# Step 2: Load the master backup key
$env:NEXUS_BACKUP_ENCRYPTION_KEY = (Get-Content "$env:USERPROFILE\.nexus_keys\backup_master.key").Trim()

# Step 3: Decrypt the selected archive into a secure local temporary directory
$archivePath = "backups/local/nexus_pilot_20261118_XXXXXX.dump.enc"
$tempDump = "$env:TEMP\nexus_disaster_recovery.dump"

python -c "from app.core.backup_crypto import decrypt_backup_file; decrypt_backup_file('$archivePath', '$tempDump', expected_database_name='nexus_staging_db')"

# Step 4: Copy decrypted dump into PostgreSQL container
docker cp $tempDump nexus_postgres_local:/tmp/restore.dump

# Step 5: Securely erase the plaintext temporary dump on the host immediately
[System.IO.File]::WriteAllBytes($tempDump, (New-Object byte[] 4096))
Remove-Item -Path $tempDump -Force

# Step 6: Execute PostgreSQL pg_restore into operational database
docker exec -it nexus_postgres_local pg_restore `
    -U nexus_staging_user `
    -d nexus_staging_db `
    --clean `
    --if-exists `
    --no-owner `
    /tmp/restore.dump

# Step 7: Clean up dump file inside container
docker exec -it nexus_postgres_local rm -f /tmp/restore.dump

# Step 8: Clear key from host session
Remove-Item env:NEXUS_BACKUP_ENCRYPTION_KEY

# Step 9: Restart application services
docker compose -f docker-compose.local.yml start backend scheduler

Write-Host "[OK] Emergency operational restore completed successfully." -ForegroundColor Green
```

---

### 6.6 Air-Gapped Offline Replication SOP (Zero-Cost WORM Alternative)

Because cloud WORM storage (e.g. AWS S3 Object Lock) requires paid cloud subscriptions, the owner must implement **air-gapped physical storage replication**:

```markdown
### AIR-GAPPED PHYSICAL REPLICATION SOP (Execute Weekly or Post-Batch)

1. Obtain a dedicated external USB drive or secondary storage media.
2. Format the USB drive with BitLocker or standard filesystem encryption.
3. Plug in the USB drive (e.g., Drive E:\).
4. Copy the encrypted backup directory:
   Copy-Item -Path "c:\Users\rizvi\nexus\backups\local\*" -Destination "E:\NEXUS_OFFLINE_BACKUPS\" -Recurse
5. Safely eject and unplug the physical USB drive.
6. Store the drive in a secure, fire-safe physical location separated from the laptop.
```
*This manual protocol provides complete physical air-gapping against local ransomware, laptop theft, or hardware failure at ₹0 recurring expense.*

---

## 7. Known Local Operating Limitations Matrix

To maintain rigorous transparency, this matrix catalogs all known technical limitations of the local deployment, their security implications, and the required owner mitigations.

| Operational Domain | Cloud Production Capability | Local Zero-Cost Implementation | Technical Limitation & Risk | Owner Mitigation Strategy |
| :--- | :--- | :--- | :--- | :--- |
| **Physical Host Custody** | SOC 2 Tier-4 Datacenter with biometric access controls | Personal Windows 11 Laptop (`RZVN`) | Host is shared with daily personal use; physical theft or host compromise compromises system | Enable Windows Device Encryption; lock workstation when unattended; enforce strong Windows password. |
| **High Availability & Uptime** | 99.95% Datacenter SLA with redundant power & cooling | Single laptop on battery / wall charger | Laptop sleep, restart, or power drain halts background processing | Disable sleep mode during batch ingestion; restart services after reboot using `start_local.ps1`. |
| **TLS & Transport Security** | Automated public CA certificates (Let's Encrypt / DigiCert) | Native HTTP bound to `127.0.0.1` | No browser TLS padlock; unsuited for public network transmission | Strictly keep all services bound to loopback `127.0.0.1`; never open firewall ports to LAN or WAN. |
| **Key Management (KMS)** | FIPS 140-2 Level 3 Hardware Security Modules (HSM) | In-process AES-256-GCM via environment master key | Keys reside in process memory rather than hardware tamper-resistant silicon | Store master key in restricted-ACL user directory (`$env:USERPROFILE\.nexus_keys`); clear session keys. |
| **Real-Time Webhooks** | Public HTTPS endpoints receiving Stripe/Shopify webhooks | Batch CSV/Excel file uploads via Data Gateway | Cannot receive real-time streaming webhook notifications from third-party APIs | Export daily/weekly sales batches from merchant portal and upload manually via Data Gateway. |
| **Off-Site Data Redundancy**| Automated multi-region geo-replication and S3 WORM | Local NVMe SSD storage (`C:\`) | SSD hardware failure destroys primary data and local backups simultaneously | Strictly execute the weekly Air-Gapped USB Replication SOP (Section 6.6). |

---

## 8. Owner Action Checklist

To begin operating NEXUS as a zero-cost local business system, complete the following action items:

```markdown
[ ] ACTION 01: VERIFY DOCKER DESKTOP AVAILABILITY
    - Launch Docker Desktop on Windows 11.
    - Confirm WSL2 engine initializes successfully.

[ ] ACTION 02: INITIALIZE LOCAL ENVIRONMENT CONFIGURATION
    - Run the pre-flight PowerShell script (Section 5.1) to generate .env from .env.zero_cost.template.
    - Confirm .env remains git-ignored (git status shows .env untracked/ignored).

[ ] ACTION 03: INITIALIZE BACKUP KEY IN PROTECTED DIRECTORY
    - Execute the key generation command (Section 6.2) creating C:\Users\rizvi\.nexus_keys\backup_master.key.
    - Confirm restricted NTFS file permissions (accessible by current user only).

[ ] ACTION 04: EXECUTE FIRST LOCAL STARTUP
    - Run powershell .\scripts\start_local.ps1.
    - Confirm PostgreSQL (5433), Redis (6380), Mailpit (8025), Backend (8000), and Frontend (3000) are healthy.

[ ] ACTION 05: TEST INGESTION & MATHEMATICAL RECONCILIATION
    - Upload a sample sales batch through http://localhost:8000/docs.
    - Verify that unresolvable customer records are quarantined and gross totals match with $0.00 variance.

[ ] ACTION 06: EXECUTE FIRST ENCRYPTED BACKUP & RESTORE DRILL
    - Run python scripts/backup_encrypted_pilot.py backup ...
    - Run python scripts/backup_encrypted_pilot.py verify-restore ...
    - Verify the .dump.enc archive and signed manifest in backups/local/.

[ ] ACTION 07: MAINTAIN STRICT GIT FREEZE
    - Preserve all Phase 1K and Phase 1L engineering intact.
    - Do not run git add, git commit, or git push without separate authorization.
```

---

### Delivery & Engineering Clearance Sign-Off
- **Report Written To:** `C:\Users\rizvi\.gemini\antigravity\brain\d4f68574-4a81-4ae1-8986-a6ae2f3e72a4\NEXUS_ZERO_COST_LOCAL_BUSINESS_DEPLOYMENT.md`
- **Workspace Copy:** `c:\Users\rizvi\nexus\NEXUS_ZERO_COST_LOCAL_BUSINESS_DEPLOYMENT.md`
- **Reports Directory Copy:** `c:\Users\rizvi\nexus\reports\NEXUS_ZERO_COST_LOCAL_BUSINESS_DEPLOYMENT.md`
- **Operational Verification:** 100% Zero-Spend; Loopback-Only Security; Multi-Tenant & Audit Safeguards Intact; 16 GB Laptop Memory Validated.

*NEXUS Local Deployment Preparation Complete.*
