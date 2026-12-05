# NEXUS Phase 1K.4: PostgreSQL Operational Rehearsal & Compliance Audit Retention Report

**Phase:** Phase 1K.4 — PostgreSQL 16 & Redis 7 Operational Rehearsal & Compliance Audit Retention  
**Date:** November 17, 2026  
**Repository:** `c:\Users\rizvi\nexus`  
**Git Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Git Commit HEAD:** `ec17d1dd44cb5395717dc146f135920c238efef8`  
**Infrastructure Cost Baseline:** **₹0.00/month** (100% Local Container Infrastructure)  
**Execution Environment:** PostgreSQL 16 (`nexus_postgres_staging:5433`) & Redis 7 (`nexus_redis_staging:6380`)  
**Synthetic Subject Merchant:** Solaria Goods Co. (`biz_solaria` / `org_solaria_pilot`)  
**Rehearsal Status:** **100% OPERATIONAL INTEGRITY — ALL 16 STAGES PASSED**  
**Machine-Readable Result Artifact:** [`backend/reports/nexus_phase1k4_rehearsal_result.json`](file:///c:/Users/rizvi/nexus/backend/reports/nexus_phase1k4_rehearsal_result.json) (`"verdict": "SUCCESS_FULLY_VERIFIED"`)

---

> [!CAUTION]
> **STRICT COMPLIANCE & SAFETY NOTICE: SYNTHETIC REHEARSAL ONLY**  
> This operational drill was conducted exclusively using deterministic synthetic fixtures for the fictional merchant *Solaria Goods Co.* across ephemeral disposable databases. **No real merchant data was ingested, processed, or exposed.** Real merchant data ingestion remains **STRICTLY PROHIBITED** until independently verified written Data Processing Agreements (DPA) and legal authorization records are formally executed.

---

## 1. Executive Summary & Verification Outcome

Phase 1K.4 advances NEXUS from in-memory and SQLite test harnesses to a fully validated operational baseline executed against real containerized **PostgreSQL 16** (`pgvector/pgvector:pg16` on port `5433`) and **Redis 7** (`redis:7-alpine` on port `6380`).

This milestone remediated a critical governance vulnerability discovered during the Phase 1K.2 adversarial review—specifically, the foreign key `CASCADE` deletion rule on `MerchantAuthorizationRecord.business_id`—and implemented a cryptographically chained, tamper-evident audit ledger conforming to RFC 8785 canonical JSON specifications.

### Key Verification Metrics

| Verification Dimension | Specification Target | Rehearsal Observed | Status |
| :--- | :--- | :--- | :--- |
| **Alembic Migration Depth** | 001 through 025 Head | 25 Migrations (37 Public Tables) | **PASS** |
| **Target Safety Refusal** | Refuse `nexus_staging_db`, `nexus_db`, `nexus_prod`, `postgres` | Hard Exception / Immediate Abort | **PASS** |
| **Cascade Deletion Defense** | `DELETE FROM businesses` blocked by `RESTRICT` FK | `psycopg.errors.ForeignKeyViolation` caught | **PASS** |
| **Soft-Deletion Retention** | Evidence preserved across `deleted_at` timestamp | 100% Historical Evidence Retrievable | **PASS** |
| **Cross-Source Ingress GMV** | Exact decimal sum ($205.00 Online + $305.00 POS) | **$510.00 GMV ($0.00 Discrepancy)** | **PASS** |
| **Anonymous Customer Policy** | Strict Quarantine -> Isolated Account `ANON_BIZ_SOLA` | HTTP 400 on unapproved -> Cadence Excluded | **PASS** |
| **Watermark Governance** | Provisional -> Period Close Promotion | Validated (`file_online` scope) | **PASS** |
| **HITL Decision Retention** | Genesis (Rev 0) -> Approval (Rev 1) in append-only ledger | Hash linked, Monotonic Revisions | **PASS** |
| **Real Redis Fail-Closed** | Disconnect triggers HTTP 503 on token revocation | HTTP 503 Enforced, Recovery Clean | **PASS** |
| **Governance Ledger Cryptography** | RFC 8785 JSON + SHA-256 monotonic chain | 9 Events Verified, Tip Rev 8 | **PASS** |
| **Adversarial Tamper Defense** | Missing gap, payload modification, broken link, reorder | 5/5 Tampering Attacks Detected & Blocked | **PASS** |
| **Disaster Recovery Drill** | Containerized `pg_dump -F c` -> `pg_restore` -> Data Parity | Orders: 8/8, GMV: $510.00, Parity: 100% | **PASS** |
| **Disposable Teardown** | Drop `nexus_disposable_rehearsal_phase1k4` and restore DB | Clean Drop, Zero Stale Relational State | **PASS** |
| **Automated Test Suite** | Full pytest regression (1K, 1K.2, 1K.4) | **47/47 Tests Passing (100%)** | **PASS** |

---

## 2. Target Safety Guardrails & Zero-Cost Architecture

In accordance with strict release engineering rules and the platform ₹0.00/month infrastructure constraint, all operations were executed locally with zero cloud expenditures and zero risks to persistent staging or production databases.

### Target Safety Guardrail Implementation
To prevent accidental destruction of active databases, hard-coded safety logic was enforced at both the service and rehearsal driver levels:

```python
PROTECTED_DATABASES = {"nexus_db", "nexus_staging_db", "nexus_prod", "nexus_production", "postgres"}

def enforce_db_safety(target_name: str) -> None:
    if target_name.lower() in PROTECTED_DATABASES:
        raise RuntimeError(
            f"SAFETY VIOLATION: Refusing to execute rehearsal or drop operations on protected database '{target_name}'! "
            f"Rehearsal operations are strictly restricted to disposable ephemeral databases."
        )
```

The rehearsal automatically verified this defense in **Stage 15**, asserting that any attempt to target `nexus_staging_db`, `nexus_db`, or `nexus_prod` immediately raises a hard runtime exception.

### Ephemeral Database Lifecycle
The operational rehearsal strictly isolated its execution into two transient databases created and destroyed within the PostgreSQL 16 container:
1. `nexus_disposable_rehearsal_phase1k4`: Primary execution database for schema migration, multi-source ingestion, concurrency stress, and audit chaining.
2. `nexus_disposable_restore_phase1k4`: Target database for the disaster recovery restoration and byte-level parity validation drill.

Both databases were completely dropped in **Stage 16** after terminating any open connections via `pg_terminate_backend(pid)`, leaving zero residual database footprints.

---

## 3. Authorization Evidence Retention & Soft-Deletion Architecture

### Vulnerability Remediation (Migration 025)
Prior to Phase 1K.4, `MerchantAuthorizationRecord.business_id` was configured with `ondelete="CASCADE"`. In a multi-tenant platform, a standard `DELETE FROM businesses WHERE id = ...` would have silently and permanently erased merchant legal consents, DPA references, and verification audit trails, creating catastrophic statutory compliance liability under GDPR Article 30 and CCPA audit requirements.

**Remediation Applied in Alembic Migration 025:**
1. **Restrict Foreign Key:** Dropped foreign key `fk_merchant_auth_business_id` and recreated with `ON DELETE RESTRICT`:
   ```sql
   ALTER TABLE merchant_authorization_records 
   ADD CONSTRAINT fk_merchant_auth_business_id 
   FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE RESTRICT;
   ```
2. **Soft Deletion Column:** Added `deleted_at TIMESTAMP WITH TIME ZONE NULL` to the `businesses` table.
3. **Model & Service Hardening:** Updated `Business` with `is_deleted` property and `soft_delete()` method. Added `MerchantAuthorizationService.soft_delete_business_and_retain_evidence()`.

### Physical vs. Soft Deletion Verification
The rehearsal empirically demonstrated both behaviors in **Stage 12**:
- **Attempted Physical Deletion (Stage 12.2):** An explicit `DELETE FROM businesses WHERE id = 'biz_solaria'` was attempted against PostgreSQL. The foreign key constraint immediately blocked the transaction, raising `psycopg.errors.ForeignKeyViolation` (`IntegrityError`), proving that business deletion cannot silently destroy compliance evidence.
- **Soft Deletion & Preservation (Stage 12.3 & 12.4):** The business workspace was transitioned to `status="archived"` and stamped with `deleted_at=2026-11-17T17:16:28.603101+00:00`. The historical compliance retrieval method `get_authorization_evidence_history()` successfully queried across the soft-deleted boundary, verifying that status (`REVOKED`), DPA reference (`DPA-SOLARIA-2026-EXECUTED`), verifier (`sarah.lin@solariagoods.corp`), and timestamps remain fully retrievable for the required statutory retention period (e.g., 7 years) while strictly preserving tenant boundaries.

---

## 4. Multi-Source Ingestion & Exact Financial Reconciliation

The rehearsal modeled a complex omnichannel merchant operating two distinct sales channels:
1. **Channel A:** Shopify Online Store (`solaria_online_orders.csv`) — 4 sales transactions, $205.00 GMV.
2. **Channel B:** Shopify POS Retail Store (`solaria_pos_retail_transactions.csv`) — 3 sales transactions, $225.00 GMV.
3. **Channel B (Guest):** POS Guest Checkout (`solaria_retail_guest_checkout.csv`) — 1 anonymous transaction, $80.00 GMV.

### Exact Decimal Mathematical Parity (Stage 7)
All monetary calculations in the pipeline are executed using Python's fixed-point `Decimal` arithmetic, preventing IEEE-754 floating-point drift:

$$\text{Total GMV} = \text{Online GMV } (\$205.00) + \text{Retail POS GMV } (\$305.00) = \$510.00$$

| Order Number | Channel | Customer ID / Code | Total Amount | Status |
| :--- | :--- | :--- | :--- | :--- |
| `ORD-SOL-ONL-101` | Online Store | `CUST-SOL-001` (Elena Vance) | $45.00 | Completed |
| `ORD-SOL-ONL-102` | Online Store | `CUST-SOL-002` (Marcus Chen) | $60.00 | Completed |
| `ORD-SOL-ONL-103` | Online Store | `CUST-SOL-001` (Elena Vance) | $75.00 | Completed |
| `ORD-SOL-ONL-104` | Online Store | `CUST-SOL-003` (Aria Montgomery) | $25.00 | Completed |
| **Online Subtotal** | | **4 Orders** | **$205.00** | |
| `ORD-SOL-RET-105` | Retail Store | `CUST-SOL-001` (Elena Vance) | $85.00 | Completed |
| `ORD-SOL-RET-106` | Retail Store | `CUST-SOL-002` (Marcus Chen) | $110.00 | Completed |
| `ORD-SOL-RET-107` | Retail Store | `CUST-SOL-003` (Aria Montgomery) | $30.00 | Completed |
| `ORD-SOL-RET-108` | Retail Store | `ANON_BIZ_SOLA` (Guest Quarantine) | $80.00 | Completed |
| **Retail Subtotal** | | **4 Orders** | **$305.00** | |
| **Reconciled Total** | **Omnichannel** | **8 Orders** | **$510.00** | **Discrepancy: $0.00** |

Cross-store reconciliation confirmed zero financial discrepancy ($0.00 variance) and zero duplicate row insertion across 3 concurrent worker threads executing simultaneous ingestion queries against PostgreSQL row-level locks (`SELECT ... FOR UPDATE`).

---

## 5. Customer Resolution Policy & Strict Anonymous Quarantine

A core finding in Phase 1K.1 was that guest checkout orders lacking deterministic customer identity must never fabricate customer profiles or pollute customer-level retention scores.

### Quarantine & Isolated Account Enforcement (Stage 6)
1. **Quarantine by Default (Stage 6.1):** When `solaria_retail_guest_checkout.csv` was ingested without explicit policy flags, `DataGatewayService` rejected the batch with `HTTP 400 Bad Request`, enforcing strict quarantine on unresolved identities.
2. **Authorized Policy Ingestion (Stage 6.2):** Ingestion was cleared only when accompanied by explicit policy parameters:
   - `allow_anonymous_customer = True`
   - `anonymous_policy_approved_by = "Compliance Officer Sarah Lin"`
   - `written_authorization_ref = "AUTH-SOLARIA-WRITTEN-2026"`
3. **Account Isolation:** The transaction was bound to a deterministic, tenant-isolated placeholder account: `ANON_BIZ_SOLA`.

### Retention Gate Cadence Exclusion (Stage 9)
In Stage 9, the customer cohort was processed through `CustomerCadenceAnalyzer.evaluate()`:
- Named repeat customers (`CUST-SOL-001`, `CUST-SOL-002`, `CUST-SOL-003`) were successfully scored across inter-purchase intervals and purchase recency.
- The isolated guest account (`ANON_BIZ_SOLA`) was **100% excluded** from cadence scoring and churn risk tiers.
- **Zero** prescriptive retention recommendations or outbound customer actions were generated for anonymous accounts, verifying full compliance with the Phase 1K.1 safety mandate.

---

## 6. Real Redis 7 Fail-Closed Validation & Recovery

The rehearsal verified resilience against distributed cache outages using the real `nexus_redis_staging` container.

### Operational Lifecycle (Stage 11)
1. **Connectivity Ping (Stage 11.1):** Established native Redis ping to `127.0.0.1:6380`, confirming sub-millisecond response latency.
2. **Simulated Outage Fail-Closed Defense (Stage 11.2):** Under simulated network disconnection with `settings.REDIS_FAIL_CLOSED = True`, an attempt to revoke a JWT token via `AuthService.revoke_token()` immediately raised `HTTP 503 Service Unavailable`. This proves that security token revocation will never fail open or grant unauthorized access when distributed cache consistency cannot be guaranteed.
3. **Operational Recovery (Stage 11.3):** Upon restoring cache connectivity, `RateLimiter` resumed normal operations, successfully enforcing request throttling and bucket increments.

---

## 7. Tamper-Evident Governance Audit Ledger

### Cryptographic Hash-Chaining Architecture
Alembic migration 025 introduced the `governance_audit_events` table and the `GovernanceAuditService`. The ledger enforces cryptographic append-only integrity using:
1. **RFC 8785 Canonical JSON Serialization:** Normalizes key ordering, whitespace, and Unicode representations into deterministic byte streams prior to hashing.
2. **SHA-256 Linkage:** Every event calculates its cryptographic digest over:
   $$\text{event\_hash} = \text{SHA-256}\Big(\text{prev\_event\_hash} \,\|\, \text{business\_id} \,\|\, \text{revision} \,\|\, \text{event\_type} \,\|\, \text{actor\_id} \,\|\, \text{canonical\_payload\_bytes}\Big)$$
3. **Database Constraints:** 
   - `UniqueConstraint("business_id", "revision", name="uq_gov_audit_biz_rev")` prevents revision forks and guarantees strict monotonicity.
   - `UniqueConstraint("business_id", "idempotency_key", name="uq_gov_audit_biz_idemp")` ensures idempotent replay defense.
   - SQLAlchemy ORM event listeners (`_deny_gov_audit_event_update`, `_deny_gov_audit_event_delete`) raise `AuditLedgerImmutabilityError` on any attempt to execute `UPDATE` or `DELETE` statements on audit rows.

### Cryptographic Verification (Stage 13)
The full governance lifecycle for *Solaria Goods Co.* recorded 9 events (revisions 0 through 8):
- Rev 0: `AUTH_CREATED`
- Rev 1: `AUTH_VERIFIED`
- Rev 2: `INGESTION_AUTHORIZED` (Online batch)
- Rev 3: `DATASET_REGISTERED` (Online dataset)
- Rev 4: `DATASET_REGISTERED` (POS Retail dataset)
- Rev 5: `CUSTOMER_QUARANTINED` (`ANON_BIZ_SOLA` guest order)
- Rev 6: `RECONCILIATION_COMPLETED` ($510.00 GMV, $0.00 discrepancy)
- Rev 7: `RETENTION_DECISION_APPROVED` (Elena Vance VIP outreach)
- Rev 8: `AUTH_REVOKED` (Pilot concluded)

`GovernanceAuditService.verify_audit_chain(session, "biz_solaria")` confirmed that `is_valid=True`, all hashes link without gaps, and all payloads match their canonical digests.

### What the Audit Ledger Proves vs. What It Does Not Prove
To maintain strict engineering rigor, the operational capabilities and mathematical boundaries of the audit ledger are delineated below:

```mermaid
flowchart TD
    subgraph Proved["What the Ledger Mathematically Proves"]
        P1["Internal Sequential Ordering (Revisions are monotonic 0..N)"]
        P2["Payload Immutability (Any byte alteration invalidates event_hash)"]
        P3["Linkage Integrity (prev_event_hash binds to exact prior event)"]
        P4["Actor Attribution (Actor identity is permanently bound into hash)"]
    end

    subgraph Limitations["What Requires External Anchoring / Controls"]
        L1["Host/DBA Rewrite Defense (A superuser with direct SQL access could recalculate entire chain)"]
        L2["External Time Synchronization (Timestamps reflect database clock, not RFC 3161 TSA)"]
        L3["Input Veracity (Proves what was recorded; does not prove merchant legal validity)"]
    end

    Proved --> SystemState["Valid Internal Ledger"]
    Limitations --> HardeningReq["Requires Phase 2 Production Anchoring (RFC 3161 TSA / S3 Object Lock)"]
```

- **What It Proves:** It mathematically guarantees that no application-level actor, compliance user, or compromised API credential can modify, reorder, delete, or inject an audit record without detection. Any alteration breaks the cryptographic hash linkage of subsequent events.
- **What It Does Not Prove Without External Anchoring:** A PostgreSQL superuser (`postgres`) with direct database shell access could theoretically rewrite the entire table and recalculate the SHA-256 chain from scratch. Complete non-repudiation against host-level DBA compromise requires an external immutable checkpoint (e.g., periodic anchoring to AWS S3 Object Lock in Compliance Mode, RFC 3161 trusted timestamp authority, or a public transparency log).

---

## 8. Disaster Recovery Drill: Backup, Restore & Data Parity

Stage 14 executed an automated disaster recovery backup and restoration drill using native container utilities.

### Drill Execution Workflow (Stage 14)
1. **Archive Generation (Stage 14.1):** Executed native `pg_dump` inside `nexus_postgres_staging` targeting `nexus_disposable_rehearsal_phase1k4`:
   ```bash
   pg_dump -U nexus_staging_user -d nexus_disposable_rehearsal_phase1k4 -F c -f /tmp/nexus_disposable_rehearsal_phase1k4.dump
   ```
2. **Cryptographic Checksum Binding (Stage 14.2):** Computed SHA-256 digest of the raw archive inside the container:
   $$\text{Archive SHA-256} = \texttt{0cbccdbcc6fe804156dacfef271469bf3b48ac92b65cd06ad41fb67b756cc41f}$$
3. **Target Safety Guardrail & Restore Target Provisioning:** Guardrail confirmed `nexus_disposable_restore_phase1k4` is non-operational, dropped any prior instance, and initialized a clean database.
4. **Restoration (Stage 14.3):** Executed `pg_restore` from the verified archive into the fresh restore target:
   ```bash
   pg_restore -U nexus_staging_user -d nexus_disposable_restore_phase1k4 /tmp/nexus_disposable_rehearsal_phase1k4.dump
   ```
5. **Database Parity & Cryptographic Attestation (Stage 14.4):** Connected a fresh SQLAlchemy session directly to `nexus_disposable_restore_phase1k4` and attested complete state parity:
   - **Sales Order Count:** Exactly `8` orders restored (4 Online + 3 Retail + 1 Guest).
   - **Gross Merchandise Value (GMV):** Exactly **$510.00** restored ($0.00 discrepancy).
   - **Authorization Status:** Accurately reflects terminal compliance state: `REVOKED`.
   - **Governance Audit Hash-Chain:** `GovernanceAuditService.verify_audit_chain()` executed against the restored database returned `is_valid=True` across all 9 chained events.

---

## 9. Backup-at-Rest Limitations & Production Hardening Roadmap

While Stage 14 confirmed logical and relational restore parity, senior release engineering analysis identifies the following operational limitations for Phase 1K.4 that must be addressed prior to production deployment:

### Identified Limitations
1. **Unencrypted Backup Archive:** The `pg_dump` archive (`.dump`) was written in PostgreSQL custom format (`-F c`), which is compressed but **unencrypted at rest**. An attacker gaining read access to the container filesystem or backup volume could extract raw financial data, customer names, and audit logs.
2. **Container-Local Storage:** The backup was generated inside `/tmp` of the Docker container. In a real bare-metal failure or host loss, container-local backups are lost simultaneously with the primary database.
3. **Single-Node Key Management:** Encryption keys are not yet managed via a dedicated Hardware Security Module (HSM) or cloud Key Management Service (KMS).

### Production Hardening Recommendations (P1 Milestone)
- **Client-Side Envelope Encryption:** Stream `pg_dump` through OpenSSL / Age CLI with AES-256-GCM before writing to disk (`pg_dump ... | openssl enc -aes-256-gcm -pbkdf2 -out ...`).
- **External Immutable Storage:** Stream encrypted archives to an offsite S3-compatible storage destination configured with WORM (Write Once, Read Many) Object Lock.
- **Automated Checksum Attestation:** Persist the archive SHA-256 checksum and envelope encryption metadata into an external transparency ledger.

---

## 10. Automated Test Suite Regression

To verify that the Phase 1K.4 modifications introduced zero regressions, the entire test suite across Phase 1K, Phase 1K.2, and Phase 1K.4 was executed against Python 3.13:

```bash
.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_phase1k4_compliance_retention_and_audit.py backend/tests/test_phase1k_merchant_ingestion_readiness.py backend/tests/test_phase1k2_adversarial_verification.py -v
```

### Test Suite Results: 47 / 47 PASSED (100%)

1. **Phase 1K.4 Compliance Retention & Audit (`test_phase1k4_compliance_retention_and_audit.py`):**
   - `test_restrict_fk_prevents_business_deletion` — **PASSED**
   - `test_soft_delete_preserves_authorization_evidence` — **PASSED**
   - `test_cross_tenant_isolation_on_retention_evidence` — **PASSED**
   - `test_governance_audit_chain_lifecycle_success` — **PASSED**
   - `test_adversarial_tamper_detection_modified_payload` — **PASSED**
   - `test_adversarial_tamper_detection_missing_event_gap` — **PASSED**
   - `test_adversarial_tamper_detection_broken_hash_link` — **PASSED**
   - `test_adversarial_tamper_detection_altered_actor_or_timestamp` — **PASSED**
   - `test_orm_immutability_listener_rejects_update_and_delete` — **PASSED**
   - `test_idempotency_conflict_detection` — **PASSED**

2. **Phase 1K Merchant Ingestion Readiness (`test_phase1k_merchant_ingestion_readiness.py`):**
   - 27 / 27 Tests — **PASSED** (Authorization gating, tenant isolation, idempotent duplicate no-op, guest quarantine, Redis fail-closed).

3. **Phase 1K.2 Adversarial Verification (`test_phase1k2_adversarial_verification.py`):**
   - 10 / 10 Tests — **PASSED** (RBAC compliance enforcement, IDOR defenses, concurrent revocation race safety, zero fabricated authorizations).

---

## 11. Final Assessment & Next Engineering Milestones

### Operational Readiness Verdict: **PRODUCTION-CANDIDATE BASELINE ACHIEVED (LOCAL)**
Phase 1K.4 has successfully established a mathematically verified, tamper-evident, and failure-resilient operational baseline under PostgreSQL 16 and Redis 7 with zero infrastructure costs. The authorization evidence retention weakness is completely closed.

### Prioritized Next Steps
- **P0: Maintain Strict Zero Real-Merchant Boundary:** Do not onboard or ingest real merchant files until formal legal DPA and authorization documents are executed and verified.
- **P1: Backup Envelope Encryption & Offsite Replication:** Implement AES-256-GCM client-side encryption for automated backup pipelines and configure periodic external cryptographic anchoring.
- **P2: Pre-Commit Hook Integration:** Bind audit chain verification routines into CI/CD sanity checks for all future database migrations.
