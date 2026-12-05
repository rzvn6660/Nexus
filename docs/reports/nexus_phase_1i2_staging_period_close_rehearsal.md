# NEXUS Phase 1I.2 — Staging Period-Close Certification Rehearsal Report

**Date:** 2026-10-30  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Database Target:** Local PostgreSQL staging `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Schema Revision:** `017_phase1f2_authoritative_ingestion_watermark`  
**Target Tenant Invariant:** `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`) — **STRICTLY UNMODIFIED & UNWATERMARKED**  
**Automated Test Census:** **99 passed in 8.56s** (9 new dedicated rehearsal tests in [`backend/tests/test_staging_period_close_rehearsal_phase1i2.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_staging_period_close_rehearsal_phase1i2.py), 0 failures)  
**Author:** Antigravity (Advanced Agentic Coding)

---

## 1. Executive Summary

Phase 1I.2 executed the complete, end-to-end rehearsal of the **Signed Period-Close Manifest Workflow** in an isolated staging fixture against the live staging PostgreSQL database (`nexus_staging_db` on `127.0.0.1:5433`). The rehearsal verified cryptographic claims verification, tabular source reconciliation, provisional watermark creation, human promotion to verified completeness, downstream cadence safety gate transitions, and strict consequential action prohibitions on automated callers.

### Key Rehearsal Results
1. **Contract & Security Claim Verification (Stage 1):** Verified that all 21 critical fields across manifest metadata, source export references, file SHA-256 hash, tabular totals, and attestation claims are canonically serialized (RFC 8785) and cryptographically bound under Ed25519 digital signatures. Any single-bit alteration of claims or payload bytes breaks verification.
2. **Positive End-to-End Certification (Stage 2):** Executed a positive rehearsal on an isolated synthetic retail fixture (`biz-rh-p1i2-...`). A 2026 Q2 period-close file (80 sales, 35 repeat customers, $8,200.00 gross revenue) accompanied by independent synthetic source-close evidence (`BATCH-P1I2-CLOSE-001`, `NetSuite_ERP`, `CLOSED_RECONCILED`) was signed with a test-only Ed25519 key, submitted, reconciled, verified, and promoted:
   - **Provisional Watermark:** Downstream safety gate correctly evaluated tenant as `diagnostic_only` (`PROVISIONAL_WATERMARK`, `is_actionable = False`).
   - **Promoted Verified Watermark:** Inside boundary (`as_of_date = 2026-06-15 <= 2026-06-30`) transitioned immediately to `actionable` (`VERIFIED_ACTIONABLE`, `is_actionable = True`, cohort size = 35 repeat buyers).
   - **Cutoff Beyond Watermark:** Evaluation past the boundary (`as_of_date = 2026-07-15 > 2026-06-30`) failed closed to `diagnostic_only` (`CUTOFF_EXCEEDS_WATERMARK`, `is_actionable = False`).
   - **Consequential Action Gate:** Automated execution requests failed closed (`is_allowed = False`, `BLOCKED_AUTOMATION_PROHIBITED`).
3. **Negative & Failure Paths (Stage 3):** Rehearsed **10 distinct failure paths** (file tampering, signature forgery, untrusted key ID, revoked key, unauthorized role, attester mismatch, contradictory source evidence, out-of-period transaction dates, duplicate transaction IDs, and backfill arrival triggering watermark invalidation). All 10 failed closed cleanly without partial data corruption or stray watermarks.
4. **Apex Tenant Invariant Verification (Stage 4):** Queried the live staging database before and after the rehearsal. Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`) remained **100% untouched**:
   - Customers: exactly **1,000**
   - Sales: exactly **3,500**
   - Sale items: exactly **11,221**
   - Registered watermarks: exactly **0**
   - Safety status: **`diagnostic_only`** (`reason_code = "MISSING_WATERMARK"`, `is_actionable = False`)
   - All **18 public schema database sequences** verified at **zero drift** ($last\_value = MAX(id)$).

---

## 2. Pre-Rehearsal Staging Audit

Prior to executing any rehearsal routines, a read-only audit of the local staging database was performed:

```powershell
& "C:\Users\rizvi\anaconda3\python.exe" scratch/verify_staging_post_rehearsal.py
```

### Baseline Audit Results
| Inspection Dimension | Verified State | Status |
| :--- | :--- | :---: |
| **Database Identity** | `nexus_staging_db` on `127.0.0.1:5433` | Verified |
| **Alembic Schema Revision** | `017_phase1f2_authoritative_ingestion_watermark` | Verified |
| **Apex Customer Count** | 1,000 rows | Preserved |
| **Apex Sales Count** | 3,500 rows | Preserved |
| **Apex Sale Items Count** | 11,221 rows | Preserved |
| **Apex Watermarks Count** | 0 active watermarks | Preserved |
| **Apex Safety Status** | `diagnostic_only` (`MISSING_WATERMARK`) | Verified |
| **Apex Cadence Actionability** | `is_actionable = False` | Enforced |
| **Public Sequence Drift** | 18 of 18 sequences synchronized ($drift = 0$) | Verified |

---

## 3. Stage 1 — Contract & Security Claim Review

Stage 1 examined the cryptographic architecture of the [`PeriodCloseManifest`](file:///C:/Users/rizvi/nexus/backend/app/schemas/manifest.py) schema and [`ManifestService`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py).

### 3.1 Bound Security Claims in Canonical Signature
To eliminate signature malleability and claim substitution, the signature covers a canonical byte representation generated via RFC 8785 JSON canonicalization rules (sorted keys, compact whitespace, UTC normalized timestamps, fixed-point decimal monetary representations). The following claims are strictly bound:

1. `manifest_id`: UUIDv4 uniquely identifying this manifest submission.
2. `business_id`: Strict tenant isolation boundary.
3. `source_id`: Declared source system (e.g. `pos`, `netsuite`, `shopify`).
4. `batch_id`: Ingestion batch identifier.
5. `provenance_type`: Must be `accounting_period_close`.
6. `period_start` & `period_end`: ISO-8601 UTC temporal boundaries.
7. `source_export_id`: Source system export run or job identifier.
8. `export_completed_at`: Upstream export completion timestamp.
9. `file_name` & `file_sha256`: Cryptographic identity of raw payload bytes.
10. `reconciliation.expected_sales_row_count`: Expected completed/shipped transaction count.
11. `reconciliation.expected_gross_total_amount`: Expected gross currency amount.
12. `reconciliation.currency`: Currency ISO code (e.g. `USD`).
13. `reconciliation.eligible_status_allowlist`: Target commercial statuses (`completed`, `shipped`).
14. `attestation.attested_by_user_id`: Attesting user ID.
15. `attestation.attester_role`: Must be `owner` or `admin`.
16. `attestation.attestation_statement`: Legal/operational completeness declaration.
17. `attestation.attested_at`: Timestamp of attestation.
18. `signature.algorithm`: `ed25519` or `hmac-sha256`.
19. `signature.key_id`: Identifier of pre-registered trusted key.

### 3.2 Trusted-Key Keystore Model
- **No In-Band Public Keys:** The manifest does **not** accept user-supplied public keys in the payload.
- **Pre-Registered Tenant Registry:** Keys must exist in [`ManifestKeyRegistry`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py#L42-L130) mapped specifically to the tenant's `business_id`.
- **Status & Expiration:** Inactive, revoked, or expired keys are immediately rejected with `PermissionError`.

### 3.3 Source Evidence Independence
A period-close manifest alone cannot prove source completeness if its assertions are produced solely from the same file being uploaded. To establish genuine evidentiary independence, [`ManifestService.verify_and_ingest_manifest`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py#L320-L400) requires corroborating source-close evidence (e.g. an ERP settlement summary, general ledger close report, or bank batch settlement record):
- `source_system`: Matches declared source platform.
- `export_batch_id`: Matches `batch_id` or `source_export_id`.
- `settlement_status`: Must be `CLOSED_RECONCILED` or `FINAL_SETTLED`.
- `reported_transaction_count`: Independently cross-checked against manifest expectation.
- `reported_gross_revenue`: Independently cross-checked against manifest monetary expectation.

### 3.4 Defensible Evidentiary Boundary
- **What this evidence proves:**
  1. The uploaded file is bit-for-bit identical to the export generated by the source system.
  2. An authorized administrative user reviewed and attested the export.
  3. Every transaction date falls strictly within $[T_{\text{start}}, T_{\text{end}}]$ with zero temporal leakage.
  4. The row counts and gross revenue match the independent source-side GL close figures.
  5. There are no duplicate transaction IDs or out-of-period sales.
- **What this evidence does NOT prove:**
  1. It does not prove that an upstream source system POS terminal did not fail to upload offline transactions before the export batch ran, unless backed by an end-of-day register z-report.
  2. It does not certify sales occurring after $T_{\text{end}}$.

---

## 4. Stage 2 — Positive End-to-End Rehearsal

A live transactional rehearsal was executed against `nexus_staging_db` using a dedicated synthetic tenant fixture (`biz-rh-p1i2-53bb72c1`) within an isolated rollback transaction block.

### 4.1 Synthetic Fixture Characteristics
- **Organization & Business:** `Rehearsal Org 53bb72c1` / `Rehearsal Retail Fixture 53bb72c1` (Specialty Retail).
- **Users:** Administrative user (`usr-admin-p1i2-53bb72c1`, role `admin`) and member user (`usr-member-p1i2-53bb72c1`, role `member`).
- **Period Bounds:** 2026-04-01 00:00:00 UTC to 2026-06-30 23:59:59 UTC (Q2 2026).
- **Customer Cohort:**
  - 35 repeat customers (2 completed sales each, spaced between April 3 and June 12, 2026).
  - 10 one-time customers (1 completed sale each, spaced in April/May 2026).
- **Totals:**
  - Completed sales: **80**
  - Gross monetary revenue: **$8,200.00** ($35 \times \$220 + 10 \times \$50$)
  - Eligible repeat buyers before June 15: **35** ($\ge 30$ minimum pilot threshold)

### 4.2 Rehearsal Execution & Safety Cascade
```mermaid
sequenceDiagram
    autonumber
    actor Admin as Finance Controller
    participant Engine as ManifestService
    participant Reg as ManifestKeyRegistry
    participant WM as WatermarkService
    participant Gate as CadenceSafetyGate
    participant Act as CadenceActionGate

    Admin->>Engine: Submit signed manifest & raw CSV & GL evidence
    Engine->>Reg: Verify Ed25519 signature & key status
    Reg-->>Engine: Signature valid & key active
    Engine->>Engine: Verify SHA-256 & reconcile 80 rows / $8,200.00
    Engine->>WM: Record provisional watermark (complete through 2026-06-30)
    WM-->>Engine: Watermark ID created (status=provisional)
    
    Admin->>Gate: Evaluate safety at 2026-06-15 (Provisional)
    Gate-->>Admin: DIAGNOSTIC_ONLY (PROVISIONAL_WATERMARK)

    Admin->>WM: Promote provisional watermark to verified
    WM-->>Admin: Watermark status=verified

    Admin->>Gate: Evaluate safety at 2026-06-15 (Inside boundary)
    Gate-->>Admin: ACTIONABLE (VERIFIED_ACTIONABLE, 35 repeat buyers)

    Admin->>Gate: Evaluate safety at 2026-07-15 (Cutoff > Watermark)
    Gate-->>Admin: DIAGNOSTIC_ONLY (CUTOFF_EXCEEDS_WATERMARK)

    Admin->>Act: Attempt automated coupon issuance
    Act-->>Admin: BLOCKED (BLOCKED_AUTOMATION_PROHIBITED)
```

### 4.3 Verified Output Evidence (Stage 2)
```json
{
  "stage_2_positive_end_to_end": {
    "manifest_id": "bdc0b85b-61d6-4b1e-b562-469bdf156482",
    "batch_id": "BATCH-P1I2-CLOSE-001",
    "expected_rows": 80,
    "expected_gross_revenue": "8200.00",
    "provisional_watermark_id": "cc454f7f-1aa2-4aa6-9c52-a750f680d3cd",
    "provisional_safety_status": "diagnostic_only",
    "provisional_reason_code": "PROVISIONAL_WATERMARK",
    "promoted_watermark_status": "verified",
    "inside_cutoff_status": "actionable",
    "inside_cutoff_is_actionable": true,
    "inside_cutoff_reason": "VERIFIED_ACTIONABLE",
    "outside_cutoff_status": "diagnostic_only",
    "outside_cutoff_reason": "CUTOFF_EXCEEDS_WATERMARK",
    "automated_action_allowed": false,
    "automated_action_status": "blocked_automation_prohibited"
  }
}
```

---

## 5. Stage 3 — Negative & Failure-Path Rehearsal

To guarantee system resilience and fail-closed safety, 10 distinct negative failure paths were simulated in the staging environment. Every path was verified to fail closed with zero watermark registration and zero uncommitted persistence:

| # | Failure Scenario | Trigger Mechanism | Observed Failure Mode / Exception | Result |
| :-: | :--- | :--- | :--- | :-: |
| **1** | **File Tampering** | Corrupted trailing byte in CSV payload | SHA-256 hash mismatch: expected `29fde4df...`, got `c5567d64...` | **FAIL-CLOSED** |
| **2** | **Signature Forgery** | Signed with untrusted attacker key | Cryptographic verification failed: Ed25519 signature is invalid | **FAIL-CLOSED** |
| **3** | **Untrusted Key** | Valid key signature, unregistered key ID | Untrusted or unregistered key_id `'unregistered-key'` | **FAIL-CLOSED** |
| **4** | **Revoked Key** | Valid key signature, revoked status | Signing key `'key-revoked'` is revoked (reason: Key compromised) | **FAIL-CLOSED** |
| **5** | **Signer Escalation** | Submitted by member role user | Attesting user does not match authenticated user / role unauthorized | **FAIL-CLOSED** |
| **6** | **Contradictory Source Evidence** | ERP report states 9,999 rows vs 80 in manifest | Source-close contradiction: source 9999 vs 80; source \$999,999 vs \$8,200 | **FAIL-CLOSED** |
| **7** | **Out-of-Bounds Date** | Row 81 dated 2026-07-10 (> June 30) | Transaction date exceeds declared `period_end` (2026-06-30T23:59:59Z) | **FAIL-CLOSED** |
| **8** | **Duplicate Transaction ID** | Duplicate `TXN-RH-00001` injected at row 81 | Duplicate transaction ID `'TXN-RH-00001'` at row 81 | **FAIL-CLOSED** |
| **9** | **Backfill Invalidation** | New transaction dated 2026-05-20 arrives | `detect_backfill_and_handle` invalidates watermark to `invalidated` | **FAIL-CLOSED** |
| **10** | **Stale Watermark** | Watermark certified complete 120 days ago | `CadenceSafetyGate` assigns `DIAGNOSTIC_ONLY` (`STALE_WATERMARK`) | **FAIL-CLOSED** |

---

## 6. Stage 4 — Invariant Verification on Apex Specialty Commerce

Following the rehearsal, the transactional changes were rolled back to preserve pristine staging state. An independent post-rehearsal audit confirmed that **Apex Specialty Commerce was completely untouched and preserved**:

```
=== POST-REHEARSAL AUDIT RESULTS ===
Alembic Revision: 017_phase1f2_authoritative_ingestion_watermark
Apex Metrics: Customers=1000, Sales=3500, Sale Items=11221, Watermarks=0
Total sequences audited: 18
Sequences with non-zero drift: 0
ALL 18 SEQUENCES HAVE ZERO DRIFT.
```

### Detailed Apex Invariant Matrix
| Metric / Invariant | Pre-Rehearsal Value | Post-Rehearsal Value | Preservation Status |
| :--- | :---: | :---: | :---: |
| **Tenant ID** | `ab044b1a-835a-4a38-bf45-62fe38624151` | `ab044b1a-835a-4a38-bf45-62fe38624151` | Unchanged |
| **Customer Records** | 1,000 | 1,000 | 100% Intact |
| **Sales Records** | 3,500 | 3,500 | 100% Intact |
| **Sale Item Records** | 11,221 | 11,221 | 100% Intact |
| **Active Watermarks** | 0 | 0 | **ZERO LEAKAGE** |
| **Safety Gate Status** | `diagnostic_only` | `diagnostic_only` | **FAIL-CLOSED** |
| **Safety Reason Code** | `MISSING_WATERMARK` | `MISSING_WATERMARK` | **ENFORCED** |
| **Actionable Flag** | `False` | `False` | **ENFORCED** |
| **Public Sequence Drift** | 0 drift across 18 seqs | 0 drift across 18 seqs | **ZERO DRIFT** |

---

## 7. Evidence Artifact Manifest

The complete rehearsal evidence and test harnesses are persisted in the repository:

| Artifact Path | Format | Description |
| :--- | :---: | :--- |
| [`scratch/phase1i2_live_staging_rehearsal.py`](file:///C:/Users/rizvi/nexus/scratch/phase1i2_live_staging_rehearsal.py) | Python | Live staging rehearsal script executing Stages 1–4 against `nexus_staging_db`. |
| [`scratch/phase1i2_rehearsal_evidence.json`](file:///C:/Users/rizvi/nexus/scratch/phase1i2_rehearsal_evidence.json) | JSON | Machine-readable evidence dump of Stages 1, 2, 3, and 4 execution results. |
| [`scratch/phase1i2_apex_invariants.json`](file:///C:/Users/rizvi/nexus/scratch/phase1i2_apex_invariants.json) | JSON | Exact pre/post invariant proof confirming Apex metrics and sequence integrity. |
| [`scratch/verify_staging_post_rehearsal.py`](file:///C:/Users/rizvi/nexus/scratch/verify_staging_post_rehearsal.py) | Python | Automated read-only audit script for schema revision, Apex metrics, and sequences. |
| [`backend/tests/test_staging_period_close_rehearsal_phase1i2.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_staging_period_close_rehearsal_phase1i2.py) | Pytest | 9 automated regression tests validating Stages 1–4 within the CI/CD framework. |
| [`backend/tests/test_signed_period_close_manifest.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_signed_period_close_manifest.py) | Pytest | 11 automated unit and integration tests for the period-close manifest engine. |

---

## 8. Pilot Readiness Recommendations & Phase 1J Transition

With the successful completion of Phase 1I.2, the cryptographic and procedural infrastructure required to safely certify tenant completeness is fully validated. The following prerequisites are established for **Phase 1J (Controlled Pilot Launch & Pre-Flight Certification)**:

1. **Definitive Decision on Benchmark CSV:** The existing sample CSV (`data/sample/sales.csv`) must remain unwatermarked and classified as unverified legacy data.
2. **Onboarding Real Upstream Sources:** To onboard Apex Specialty Commerce for an actionable pilot, a genuine upstream sales source (e.g. NetSuite ERP or Shopify POS) must be connected, export batches generated, and an authorized administrative controller must attest the period close with an independent GL summary.
3. **Dual-Key Custody:** Tenant signing keys must be generated and held exclusively by the tenant's authorized administrative staff in a secure KMS/HSM or encrypted credential store.
4. **Human Review Enforcement:** Controlled pilot operations must strictly maintain human-in-the-loop review. Under no circumstances may automated marketing or outreach integrations be granted bypass flags.

