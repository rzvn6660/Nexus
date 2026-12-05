# NEXUS — Owner Data Privacy and Security Operating Manual
**Scope:** Zero-Cost Owner-Operated Local Business System  
**Budget Baseline:** Strictly **₹0.00 / month (\$0.00 / mo)**  
**Operating Posture:** Private Workstation Host (`RZVN` - Windows 11 Home)  
**Network Boundary:** Strictly Bound to Localhost (`127.0.0.1` Loopback Only)  
**Classification:** Operational Security & Privacy Clearance Standard  
**Document Identifier:** `NEXUS_OWNER_DATA_PRIVACY_AND_SECURITY_MANUAL.md`

---

> [!IMPORTANT]
> **GOVERNANCE & DATA PROTECTION DIRECTIVE**  
> This manual governs the handling, processing, protection, and retention of business financial records and customer personal data in the owner-operated NEXUS deployment.  
> **NO REAL BUSINESS DATA HAS BEEN INGESTED DURING THIS ASSIGNMENT.**  
> The procedures, security boundaries, and checklists established herein must be formally acknowledged by the owner prior to the ingestion of the first real commercial dataset.

---

## Table of Contents
1. [Verified Host and Application Protections Audit](#1-verified-host-and-application-protections-audit)
2. [Data Minimization & Ingestion Hygiene Standard](#2-data-minimization--ingestion-hygiene-standard)
   - 2.1 [Permitted & Required CSV Schema Fields](#21-permitted--required-csv-schema-fields)
   - 2.2 [Strictly Prohibited Sensitive Data Categories](#22-strictly-prohibited-sensitive-data-categories)
   - 2.3 [Customer Identity Handling & Quarantine Policy](#23-customer-identity-handling--quarantine-policy)
   - 2.4 [Staging File Retention & Filesystem Sanitization](#24-staging-file-retention--filesystem-sanitization)
   - 2.5 [Executive Report Privacy & Pulse Access Controls](#25-executive-report-privacy--pulse-access-controls)
   - 2.6 [Data Deletion & DSAR Erasure Workflows](#26-data-deletion--dsar-erasure-workflows)
3. [Security Incident Response Procedures](#3-security-incident-response-procedures)
   - 3.1 [Scenario 1: Suspected Customer Personal Data Leakage](#31-scenario-1-suspected-customer-personal-data-leakage)
   - 3.2 [Scenario 2: Host Malware or Ransomware Infection](#32-scenario-2-host-malware-or-ransomware-infection)
   - 3.3 [Scenario 3: Lost or Stolen Laptop](#33-scenario-3-lost-or-stolen-laptop)
   - 3.4 [Scenario 4: Compromised User Credentials / JWT Secrets](#34-scenario-4-compromised-user-credentials--jwt-secrets)
   - 3.5 [Scenario 5: Lost Backup Master Encryption Key](#35-scenario-5-lost-backup-master-encryption-key)
   - 3.6 [Scenario 6: Unauthorized Administrative Access](#36-scenario-6-unauthorized-administrative-access)
   - 3.7 [Scenario 7: Corrupted Database Backup Archive](#37-scenario-7-corrupted-database-backup-archive)
   - 3.8 [Statutory Breach Notification Guidelines](#38-statutory-breach-notification-guidelines)
4. [Owner Operating Checklist (Routines)](#4-owner-operating-checklist-routines)
   - 4.1 [Daily Operational Security Routine](#41-daily-operational-security-routine)
   - 4.2 [Weekly Maintenance & Backup Routine](#42-weekly-maintenance--backup-routine)
   - 4.3 [Monthly Governance & Hygiene Routine](#43-monthly-governance--hygiene-routine)
5. [Known Operational Gaps & Local Risk Mitigations](#5-known-operational-gaps--local-risk-mitigations)
6. [Official Real Business Data Import Decision](#6-official-real-business-data-import-decision)

---

## 1. Verified Host and Application Protections Audit

A comprehensive, read-only inspection was executed directly on the host system (`RZVN`) to verify the real-world operational status of all protection layers.

```
+---------------------------------------------------------------------------------------------------+
| HOST & APPLICATION SECURITY CONTROLS AUDIT                                                        |
+------------------------------+------------------------------------+-------------------------------+
| SECURITY COMPONENT           | VERIFIED HOST TELEMETRY            | OPERATIONAL STATUS            |
+------------------------------+------------------------------------+-------------------------------+
| Windows Firewall             | Registry: Domain, Private, Public  | ACTIVE (EnableFirewall = 1)   |
| Endpoint Antivirus (AV)      | McAfee Suite v1.40.161.1           | INSTALLED & ACTIVE            |
| Host Operating System        | Windows 11 Home (Build 26300.0)    | Current Workstation OS        |
| Windows User Account         | rzvn\rizvi (SID S-1-5-21...-1001)  | Non-elevated filtered token   |
| Full-Disk Encryption         | BDESVC Start = 3 (Demand start)    | CONDITIONAL (Settings Check)  |
| Network Port Binding         | All services bound to 127.0.0.1    | VERIFIED (100% Loopback)      |
| PostgreSQL Authentication    | Required via POSTGRES_PASSWORD     | VERIFIED (Strong secret)      |
| Redis Cache Authentication   | In-memory store on 127.0.0.1:6380  | VERIFIED (Fail-closed active) |
| Backup Encryption (At Rest)  | Authenticated AES-256-GCM (NXBKENC1)| VERIFIED (Tested in Python)  |
| Key Custody Separation       | Stored in $env:USERPROFILE\.nexus_keys| VERIFIED (Outside repo/git)|
| Disposable Restore Guardrail | Rejects operational DB names       | VERIFIED (Tested in Python)   |
| Database Audit Immutability  | BEFORE UPDATE/DELETE engine triggers| VERIFIED (Migration 026)     |
| Credential Redaction in Logs | Regex & URL userinfo scrubbing     | VERIFIED (app.core.cache/kms) |
+------------------------------+------------------------------------+-------------------------------+
```

### Detailed Inspection Findings
1. **Windows Firewall Status:** Verified directly in the Windows Registry (`HKLM:\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy`). All three profiles—`DomainProfile`, `StandardProfile` (Private), and `PublicProfile`—have `EnableFirewall = 1`. Inbound connections to unsolicited ports are blocked by default.
2. **Endpoint Antivirus:** Verified that `McAfee` (Version 1.40.161.1, McAfee LLC) is installed and active on the workstation. Windows Defender operates in coordination with the registered endpoint protection suite.
3. **User Account Privilege Filtering:** The session runs under local user `rzvn\rizvi`. Administrative privileges are protected by Windows User Account Control (UAC) token filtering (`BUILTIN\Administrators` is set to "Group used for deny only" in normal execution), preventing background processes from modifying system files without interactive elevation.
4. **Full-Disk Encryption Reality:** The operating system is Windows 11 Home. Unlike Windows Pro, Windows Home does not expose enterprise BitLocker Group Policy controls; instead, it provides **OEM Device Encryption** (powered by BitLocker technology) if supported by the motherboard TPM 2.0. The owner must verify that Device Encryption is toggled **ON** in Windows Settings.
5. **Network Port Isolation:** Verified that `docker-compose.local.yml`, `docker-compose.yml`, and `docker-compose.pilot.yml` bind **100% of published ports strictly to `127.0.0.1`** (PostgreSQL on `127.0.0.1:5433`, Redis on `127.0.0.1:6380`, API on `127.0.0.1:8000`, UI on `127.0.0.1:3000`, Mailpit on `127.0.0.1:1025`/`8025`). Zero ports are exposed to `0.0.0.0` or reachable from the local Wi-Fi network.
6. **Backup Encryption & Key Custody:** Backups use `NXBKENC1` authenticated AES-256-GCM encryption with 12-byte CSPRNG nonces and SHA-256 plaintext integrity validation. The master encryption key is kept strictly outside the repository in `$env:USERPROFILE\.nexus_keys\backup_master.key`, which is protected by Windows NTFS user-only ACLs and completely excluded from Git (`.gitignore`).
7. **Database Audit Immutability:** Engine triggers (`trg_protect_governance_audit_immutability` and `trg_protect_decision_audit_immutability`) block runtime modification or deletion of governance and decision audit records.

---

## 2. Data Minimization & Ingestion Hygiene Standard

To comply with data privacy principles (including the Digital Personal Data Protection Act, 2023 and GDPR Article 5), NEXUS enforces strict **data minimization**. Only fields strictly necessary for financial reconciliation and customer cadence modeling are permitted.

```
+---------------------------------------------------------------------------------------------------+
| NEXUS DATA MINIMIZATION BOUNDARY                                                                  |
|                                                                                                   |
|  [PERMITTED CSV FIELDS ONLY]                                                                      |
|  Sale:     date, amount, customer_code, order_number, payment_method, channel, discount, tax      |
|  Customer: customer_code, name, email, city, customer_segment, acquisition_date                   |
|  Product:  sku, name, category, subcategory, unit_cost, selling_price                             |
|                                                                                                   |
|  ============================== STRICT PROHIBITION BARRIER ====================================  |
|                                                                                                   |
|  [STRICTLY PROHIBITED - IMMEDIATE REJECTION]                                                      |
|  - NO Payment Card Numbers (PAN, CVV, Card PINs, Expiry Dates)                                   |
|  - NO Bank Account Details (Account numbers, IFSC, Routing/IBAN numbers, NetBanking passwords)     |
|  - NO Government National Identifiers (Aadhaar, PAN, SSN, Passport, Driver's License)             |
|  - NO Sensitive Personal Data (Health records, biometric data, political/religious affiliations)  |
|  - NO Passwords, API Tokens, or Secrets of any third-party system                                 |
+---------------------------------------------------------------------------------------------------+
```

### 2.1 Permitted & Required CSV Schema Fields

| Entity Name | Mandatory Required Fields | Permitted Optional Fields | Data Type / Format |
| :--- | :--- | :--- | :--- |
| **`Sale`** | `date`, `amount` | `customer_code`, `order_number`, `payment_method`, `channel`, `discount_amount`, `tax_amount`, `total_amount`, `status` | Date: `YYYY-MM-DD`<br>Amounts: Decimal (`1250.50`)<br>Status: String |
| **`Customer`** | `customer_code`, `name` | `email`, `city`, `customer_segment`, `acquisition_date` | Identifiers: Alphanumeric<br>Email: Standard RFC 5322<br>City: String |
| **`Product`** | `sku`, `name`, `selling_price` | `category`, `subcategory`, `unit_cost` | SKU: Alphanumeric code<br>Prices: Positive decimal |
| **`Inventory`** | `sku`, `quantity_on_hand` | `reorder_point`, `warehouse_location` | Quantity: Integer |
| **`Expense`** | `date`, `amount`, `category` | `description`, `vendor_name`, `payment_method` | Date: `YYYY-MM-DD`<br>Amount: Positive decimal |

### 2.2 Strictly Prohibited Sensitive Data Categories
The owner must inspect every raw business CSV export prior to upload. The following data columns **must be stripped or never exported**:
1. **Payment Card Information (PCI-DSS):** Full credit/debit card numbers (PANs), card security codes (CVV/CVC), PINs, or magnetic stripe data.
2. **Banking Credentials:** Bank account numbers, IFSC codes, SWIFT codes, UPI PINs, or net banking login identifiers.
3. **Government Identification Numbers:** Permanent Account Numbers (PAN), Aadhaar numbers, Social Security Numbers (SSN), Passport numbers, or Voter IDs.
4. **Special Category / Biometric Data:** Fingerprints, facial geometry, medical records, or demographic profiling.
5. **Credentials and Keys:** Passwords, API keys, private keys, or session tokens.

### 2.3 Customer Identity Handling & Quarantine Policy
- **Zero Silent Drops:** No uploaded transaction is ever discarded or ignored.
- **Strict Quarantine:** If a `Sale` record lacks a valid, resolvable `customer_code`, the transaction is automatically assigned to the **Quarantine Partition** (`allow_quarantined_anonymous=False`).
- **Quarantine Safeguards:** Quarantined rows are preserved in the financial database to ensure the gross revenue and sales ledger reconcile to `$0.00` variance, but they are **strictly barred** from generating customer-level retention scores, churn predictions, or actionable marketing events.
- **Zero Synthetic Identities:** The system will never fabricate a fictional customer profile to resolve an anonymous transaction.

### 2.4 Staging File Retention & Filesystem Sanitization
- When CSV files are uploaded via the Data Gateway, they are stored temporarily in `./data/uploads`.
- **Retention Limit:** Staging CSV files are retained for **fourteen (14) calendar days** post-period-close certification to allow operational auditing.
- **Sanitization Command:** Once reconciled and certified, the owner must purge raw staging files:
  ```powershell
  # Permanently remove raw staging files older than 14 days:
  Get-ChildItem -Path "data\uploads\*" -Include "*.csv","*.xlsx" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-14) } | Remove-Item -Force
  ```

### 2.5 Executive Report Privacy & Pulse Access Controls
- Generated Pulse executive PDF reports are stored in `./data/reports` and delivered locally via Mailpit (`http://127.0.0.1:8025`).
- Reports contain aggregate financial summaries, revenue cadence, and cohort curves.
- **Zero Automated Customer Communication:** Automated messaging to end-customers is disabled in code (`LIVE_PILOT_ALLOW_AUTOMATED_CUSTOMER_MESSAGING=false`).
- **Recipient Whitelist:** Pulse report distribution requires an explicit `OPTED_IN` record in `pulse_recipient_preferences` for each internal manager email address.

### 2.6 Data Deletion & DSAR Erasure Workflows
If an individual customer exercises their statutory right to erasure (Data Subject Access Request - DSAR):
1. Run the built-in PII redaction routine:
   ```python
   # Execute inside python venv:
   from app.services.auth_service import AuthService
   AuthService.erase_customer_pii_for_dsar(db_session, customer_id="CUST-10492")
   ```
2. **Financial Preservation Invariant:** Customer name is overwritten with `ANONYMIZED_USER_[HASH]`, email with `redacted-[hash]@anonymized.local`, and phone with `REDACTED`. Historical sales transactions, order timestamps, and purchase amounts are preserved in an anonymized state, maintaining exact mathematical ledger reconciliation.

---

## 3. Security Incident Response Procedures

This section provides practical, step-by-step procedures for seven specific threat scenarios, detailing immediate containment, evidence preservation, recovery, and notification requirements.

```
+---------------------------------------------------------------------------------------------------+
| SECURITY INCIDENT RESPONSE FRAMEWORK                                                              |
|                                                                                                   |
|  PHASE 1: CONTAINMENT          PHASE 2: EVIDENCE PRESERVATION    PHASE 3: RECOVERY & RESTORE     |
|  - Stop Docker stack           - Preserve container logs         - Verify backup integrity       |
|  - Revoke JWT / kill sessions  - Export HMAC audit checkpoints   - Restore into clean database   |
|  - Disconnect network / Wi-Fi  - Compute forensic file hashes    - Rotate all encryption secrets |
+---------------------------------------------------------------------------------------------------+
```

---

### 3.1 Scenario 1: Suspected Customer Personal Data Leakage
*Trigger: Suspicion that customer personal data (names, emails, transaction histories) was accessed by an unauthorized local user, process, or exported insecurely.*

1. **Immediate Containment:**
   - Immediately stop all NEXUS services to freeze database read access:
     ```powershell
     powershell .\scripts\stop_local.ps1
     ```
   - Disconnect the laptop from Wi-Fi and ethernet to prevent outbound data exfiltration.
2. **Evidence Preservation:**
   - Export container access logs and API correlation records:
     ```powershell
     docker logs nexus_backend_local > "C:\Users\rizvi\.nexus_keys\incident_backend.log"
     ```
   - Run audit verification to detect unauthorized queries:
     ```python
     from app.services.governance_audit_service import GovernanceAuditService
     GovernanceAuditService.verify_audit_chain(db, business_id)
     ```
3. **Remediation & Recovery:**
   - Identify the source of the leak (e.g. unencrypted export left on Desktop).
   - Securely shred the exposed file using Windows SDelete or multi-pass overwrite.
   - Rotate application JWT secrets (`AUTH_JWT_SECRET`) in `.env`.
4. **Notification:**
   - If personal data of external individuals was compromised, assess obligations under the Digital Personal Data Protection Act (DPDPA 2023) or GDPR (notify impacted individuals / Data Protection Board if high risk).

---

### 3.2 Scenario 2: Host Malware or Ransomware Infection
*Trigger: Antivirus alert (McAfee), unusual file modifications, or ransomware note detected on the laptop.*

1. **Immediate Containment:**
   - **Immediately disconnect all network connections** (turn on Airplane Mode; unplug Ethernet).
   - Do **NOT** connect any external backup USB drives.
   - Power down the laptop if active encryption of files is observed.
2. **Evidence Preservation & Assessment:**
   - Take photos of screen alerts or ransom notices for forensics.
   - Boot into Windows Safe Mode or use an offline rescue USB to run a complete antivirus scan.
3. **Recovery:**
   - If the system cannot be cleanly disinfected, perform a clean operating system reinstall.
   - Re-clone the repository from clean source control.
   - Retrieve the most recent air-gapped encrypted backup archive (`.dump.enc`) from the offline USB drive.
   - Re-initialize `.env` with new secrets and restore the database using `verify-restore`.

---

### 3.3 Scenario 3: Lost or Stolen Laptop
*Trigger: The physical Windows 11 laptop is lost, misplaced, or stolen.*

1. **Immediate Containment:**
   - If the laptop was connected to a Microsoft account, immediately access `account.microsoft.com/devices` from another device and trigger **"Find My Device"** followed by **"Lock Device"**.
   - Remotely revoke all active Microsoft account sessions and change your master password.
2. **Exposure Assessment:**
   - If **Windows Device Encryption / BitLocker** was active: The NVMe SSD data cannot be read without the TPM key or recovery key. Risk of offline data extraction is extremely low.
   - If **Device Encryption was NOT active**: Treat all local databases, `.env` secrets, and staging files as potentially compromised.
3. **Credential Invalidation:**
   - Immediately rotate all credentials stored in `.env` (PostgreSQL passwords, JWT secrets, local KMS keys).
   - Revoke any API keys or tokens associated with the owner's email account.
4. **Notification:**
   - If unencrypted customer personal data was stored on the stolen device without full-disk encryption, notify affected data subjects and relevant regulatory authorities within 72 hours.

---

### 3.4 Scenario 4: Compromised User Credentials / JWT Secrets
*Trigger: The owner's password, `.env` file, or `AUTH_JWT_SECRET` is accidentally committed to public Git or exposed to an unauthorized third party.*

1. **Immediate Containment:**
   - Stop NEXUS services: `powershell .\scripts\stop_local.ps1`.
   - Invalidate all active user sessions by flushing Redis:
     ```powershell
     docker exec -it nexus_redis_local redis-cli FLUSHALL
     ```
2. **Secret Rotation:**
   - Generate fresh cryptographically secure 256-bit secrets for `.env`:
     ```powershell
     $newSecKey = [System.Guid]::NewGuid().ToString("N") + [System.Guid]::NewGuid().ToString("N")
     $newJwtSec = [System.Guid]::NewGuid().ToString("N") + [System.Guid]::NewGuid().ToString("N")
     # Update .env with new SECRET_KEY and AUTH_JWT_SECRET
     ```
   - Update user password via `AuthService.hash_password`.
3. **Verification:**
   - Restart services (`start_local.ps1`). Confirm old JWT tokens are rejected with `HTTP 401 Unauthorized`.

---

### 3.5 Scenario 5: Lost Backup Master Encryption Key
*Trigger: The file `$env:USERPROFILE\.nexus_keys\backup_master.key` is accidentally deleted, overwritten, or inaccessible.*

1. **Immediate Impact Assessment:**
   - Existing encrypted backups (`.dump.enc`) **cannot be decrypted** without this key. AES-256-GCM is mathematically irreversible.
   - The active PostgreSQL database volume (`nexus_postgres_staging_data`) is **still intact and operational**.
2. **Immediate Remediation Workflow:**
   - Do **NOT** delete the operational database.
   - Check if an offline copy of the key exists on your secure recovery USB drive.
   - If the key is permanently unrecoverable:
     1. Generate a **new** master backup key immediately:
        ```powershell
        $newKey = [Convert]::ToBase64String((1..32 | ForEach-Object { Get-Random -Minimum 0 -Maximum 256 }))
        Set-Content -Path "$env:USERPROFILE\.nexus_keys\backup_master.key" -Value $newKey
        ```
     2. Immediately execute a fresh backup using the new key:
        ```powershell
        python scripts/backup_encrypted_pilot.py backup --container nexus_postgres_local --db nexus_staging_db --user nexus_staging_user --output-dir backups/local
        ```
     3. Verify the new backup decrypts cleanly using `verify-restore`.
     4. Archive old undecryptable `.dump.enc` files into an obsolete folder.

---

### 3.6 Scenario 6: Unauthorized Administrative Access
*Trigger: Unknown user records created in database, unexpected audit log events, or unrecognized login sessions detected.*

1. **Immediate Containment:**
   - Immediately execute the pilot access kill-switch:
     ```python
     from app.services.authorization_service import MerchantAuthorizationService
     MerchantAuthorizationService.revoke_organization_pilot_access(
         db, business_id, actor="owner_incident_response", reason="UNAUTHORIZED_ACCESS_DETECTED"
     )
     ```
   - Terminate all Redis session tokens (`FLUSHALL`).
2. **Forensic Audit Chain Verification:**
   - Check `governance_audit_events` for unauthorized insertions:
     ```python
     from app.services.governance_audit_service import GovernanceAuditService
     result = GovernanceAuditService.verify_audit_chain(db, organization_id)
     print("Audit Chain Valid:", result["is_valid"])
     ```
   - Any broken hash preimage identifies the exact tampering timestamp.
3. **Account Sanitization:**
   - Deactivate all unrecognized accounts (`is_active=False`).
   - Rotate database passwords and JWT secrets.

---

### 3.7 Scenario 7: Corrupted Database Backup Archive
*Trigger: `verify-restore` fails with `BackupCryptoError: Invalid encrypted backup format` or GCM authentication tag mismatch.*

1. **Immediate Action:**
   - Do **NOT** overwrite the operational database.
   - Quarantine the corrupted archive (`.dump.enc.corrupt`).
2. **Determine Scope:**
   - Test preceding backup archives in `backups/local/` to identify the most recent valid backup.
   - Verify file integrity using the SHA-256 hash in `.manifest.json`.
3. **Execute Immediate Fresh Backup:**
   - If the active PostgreSQL database is healthy, take a new backup immediately:
     ```powershell
     python scripts/backup_encrypted_pilot.py backup --container nexus_postgres_local --db nexus_staging_db --user nexus_staging_user --output-dir backups/local
     ```
   - Re-test with `verify-restore` to confirm the fresh archive is valid.

---

### 3.8 Statutory Breach Notification Guidelines
In the event of confirmed unauthorized access or exfiltration of customer personal data:
- **India (DPDPA 2023):** Under Section 8(6), the Data Fiduciary must notify the Data Protection Board of India and each affected Data Subject in such form and manner as prescribed.
- **European Union (GDPR):** If processing EU customer data, Article 33 requires notification to the supervisory authority within **72 hours** of becoming aware of the breach, unless unlikely to result in risk to individuals.
- **Contractual SLA:** Notify affected merchant business partners within **72 hours** with details of the affected records, containment measures, and remediation steps.

---

## 4. Owner Operating Checklist (Routines)

To ensure ongoing data security, the owner must adhere to the following daily, weekly, and monthly operational checklists:

```
+---------------------------------------------------------------------------------------------------+
| OWNER SECURITY ROUTINE CALENDAR                                                                   |
|   - DAILY:   Pre-flight check, loopback verification, graceful shutdown                           |
|   - WEEKLY:  Encrypted backup, verify-restore drill, air-gapped USB replication, AV update        |
|   - MONTHLY: Staging file shredding, key rotation review, access audit, Windows security updates |
+---------------------------------------------------------------------------------------------------+
```

### 4.1 Daily Operational Security Routine
- [ ] **1. Clean Startup:** Start services via `powershell .\scripts\start_local.ps1`.
- [ ] **2. Loopback Port Verification:** Confirm ports are bound strictly to `127.0.0.1` by checking `netstat -ano | findstr 127.0.0.1`. Confirm NO ports are open on `0.0.0.0`.
- [ ] **3. Ingestion Review:** Verify uploaded CSVs match permitted schemas and that unresolvable customer rows are quarantined.
- [ ] **4. Reconciliation Gate:** Verify that gross revenue reconciles with an exact `$0.00` discrepancy against the source export.
- [ ] **5. Graceful Shutdown:** At the end of the working day, execute `powershell .\scripts\stop_local.ps1`. Never leave database containers running unattended overnight.
- [ ] **6. Workstation Lock:** Lock the Windows session (`Win + L`) whenever stepping away from the laptop.

### 4.2 Weekly Maintenance & Backup Routine
- [ ] **1. Execute Encrypted Backup:**
  ```powershell
  $env:NEXUS_BACKUP_ENCRYPTION_KEY = (Get-Content "$env:USERPROFILE\.nexus_keys\backup_master.key").Trim()
  python scripts/backup_encrypted_pilot.py backup --container nexus_postgres_local --db nexus_staging_db --user nexus_staging_user --output-dir backups/local
  Remove-Item env:NEXUS_BACKUP_ENCRYPTION_KEY
  ```
- [ ] **2. Execute Non-Destructive Restore Drill:**
  Run `verify-restore` on the newly generated archive to confirm cryptographic tag validity and schema integrity.
- [ ] **3. Air-Gapped USB Replication:** Plug in your offline BitLocker-encrypted USB drive, copy the `backups/local/` directory, safely eject the drive, and store it in a secure physical location.
- [ ] **4. Endpoint Antivirus Update:** Check McAfee Antivirus definitions and run a quick system scan.

### 4.3 Monthly Governance & Hygiene Routine
- [ ] **1. Staging Upload Shredding:** Purge raw CSV files older than 14 days from `./data/uploads`.
- [ ] **2. Audit Chain Verification:** Run `GovernanceAuditService.verify_audit_chain` to certify that zero audit records have been tampered with or skipped.
- [ ] **3. User Account Audit:** Review active accounts in PostgreSQL; verify no unauthorized users exist.
- [ ] **4. Windows Security Updates:** Check Windows Update and apply all critical security and firmware patches.
- [ ] **5. Backup Rotation:** Prune encrypted backup archives in `backups/local/` older than 90 days, retaining at least the 4 most recent weekly snapshots.

---

## 5. Known Operational Gaps & Local Risk Mitigations

```
+---------------------------------------------------------------------------------------------------+
| KNOWN GAPS & OWNER MITIGATION MATRIX                                                              |
+--------------------------+------------------------------+-----------------------------------------+
| OPERATIONAL DOMAIN       | IDENTIFIED REAL-WORLD GAP    | MANDATORY OWNER MITIGATION              |
+--------------------------+------------------------------+-----------------------------------------+
| Physical Host Custody    | Laptop is a shared personal  | Enable Windows Device Encryption.       |
|                          | workstation without SOC 2    | Set 5-minute screen lock timeout.       |
|                          | physical perimeter controls. | Enforce complex alphanumeric password.  |
+--------------------------+------------------------------+-----------------------------------------+
| Off-Site WORM Storage    | Cloud WORM is not available  | Strictly execute weekly Air-Gapped      |
|                          | at ₹0/month budget; local    | USB drive copy procedure. Disconnect    |
|                          | backups share the same SSD.  | drive immediately after backup.         |
+--------------------------+------------------------------+-----------------------------------------+
| Transport Security (TLS) | System uses native HTTP on   | Keep 100% of services bound to 127.0.0.1|
|                          | 127.0.0.1 without public CA. | Never bind to 0.0.0.0 or LAN IP.        |
+--------------------------+------------------------------+-----------------------------------------+
| Hardware KMS / HSM       | Master keys stored in memory | Store key in restricted-ACL user folder |
|                          | rather than hardware silicon | ($env:USERPROFILE\.nexus_keys\). Clear  |
|                          | tamper-resistant module.     | session environment variables promptly. |
+--------------------------+------------------------------+-----------------------------------------+
| Uptime & Crash Recovery  | Laptop sleep/power loss halts| Disable sleep mode during batch runs.   |
|                          | background tasks.            | Restart via start_local.ps1 on boot.    |
+--------------------------+------------------------------+-----------------------------------------+
```

---

## 6. Official Real Business Data Import Decision

Based on the empirical verification of all system safeguards, cryptographic engines, and network isolation boundaries:

### FINAL CLEARANCE DECISION: **CONDITIONAL APPROVAL**

```
====================================================================================================
               DATA PRIVACY & SECURITY READINESS GATE: CONDITIONAL APPROVAL
====================================================================================================
  Application & System Layer:     FULLY READY (100% Loopback, AES-256-GCM, Audit Triggers Active)
  Operational Infrastructure:     READY FOR OWNER-OPERATED USE (₹0 Budget Maintained)
  First Real Business Import:     CONDITIONALLY APPROVED upon completion of Owner Pre-Flight Gate
====================================================================================================
```

### Mandatory 5-Step Owner Pre-Import Action Gate
The owner is authorized to import the first real business dataset **ONLY AFTER** completing these five physical and operational actions:

```markdown
[ ] GATE ACTION 1: CONFIRM WINDOWS DEVICE ENCRYPTION IS ACTIVE
    - Open Windows Settings -> Privacy & Security -> Device Encryption.
    - Confirm the toggle is set to "ON". (If unsupported, ensure BitLocker or a secondary 
      encrypted volume e.g. VeraCrypt is used for the nexus workspace directory).

[ ] GATE ACTION 2: ENFORCE WORKSTATION SCREEN TIMEOUT
    - Open Windows Settings -> System -> Power & Battery -> Screen and Sleep.
    - Set "Turn off my screen after" to 5 minutes or less on battery and plugged in.
    - Require Windows password / PIN immediately on wake.

[ ] GATE ACTION 3: INITIALIZE MASTER BACKUP KEY IN PROTECTED DIRECTORY
    - Verify that C:\Users\rizvi\.nexus_keys\backup_master.key exists.
    - Confirm file permissions are restricted to your Windows account only.

[ ] GATE ACTION 4: SANITIZE RAW BUSINESS CSV PRIOR TO UPLOAD
    - Inspect your real sales CSV export in Excel or text editor.
    - Confirm all prohibited columns (credit cards, bank accounts, Aadhaar/PAN IDs) are ABSENT.
    - Confirm required columns (date, amount, customer_code) are present.

[ ] GATE ACTION 5: DESIGNATE AIR-GAPPED BACKUP USB STORAGE
    - Prepare an external USB drive formatted with BitLocker or encryption.
    - Designate it as the official offline WORM destination for weekly backups.
```

*Once all five Gate Actions are checked off, the owner may safely execute the first live business data import in accordance with Section 5 of this manual.*

---

### Verification and Delivery Sign-Off
- **Report Written To:** `C:\Users\rizvi\.gemini\antigravity\brain\d4f68574-4a81-4ae1-8986-a6ae2f3e72a4\NEXUS_OWNER_DATA_PRIVACY_AND_SECURITY_MANUAL.md`
- **Workspace Copy:** `c:\Users\rizvi\nexus\NEXUS_OWNER_DATA_PRIVACY_AND_SECURITY_MANUAL.md`
- **Reports Copy:** `c:\Users\rizvi\nexus\reports\NEXUS_OWNER_DATA_PRIVACY_AND_SECURITY_MANUAL.md`
- **Git State:** 100% Preserved. 0 staged files. No commits, no pushes.

*NEXUS Owner Data Privacy and Security Manual certified.*
