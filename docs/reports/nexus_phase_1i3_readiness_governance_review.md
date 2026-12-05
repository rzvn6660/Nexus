# NEXUS Phase 1I.3 — Production-Grade Readiness and Governance Review Report

**Date:** 2026-10-30  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Database Target:** Local PostgreSQL staging `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Schema Revision:** `017_phase1f2_authoritative_ingestion_watermark`  
**Target Tenant Invariant:** `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`) — **STRICTLY UNMODIFIED & UNWATERMARKED**  
**Automated Test Census:** **105 passed in 8.57s** across 9 test suites (6 new governance tests in [`backend/tests/test_readiness_governance_phase1i3.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_readiness_governance_phase1i3.py), 0 failures)  
**Author:** Antigravity (Advanced Agentic Coding)

---

## 1. Executive Summary

Phase 1I.3 conducted an exhaustive architecture, security, and operational-readiness review of the **Signed Period-Close Manifest Engine** and **Authoritative Ingestion Watermark Lifecycle** prior to certifying any real customer data or authorizing controlled pilot interventions.

### Overall Governance Verdict: **CONDITIONAL GO WITH PRE-PILOT REMEDIATIONS**
The cryptographic schema contract, RFC 8785 canonicalization, tenant-scoping authorization, and downstream cadence safety gates ([`CadenceSafetyGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py) & [`CadenceActionGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py)) are architecturally sound and fail closed by design. Automated interventions are strictly prohibited at the application layer, and zero automated outreach adapters exist in the repository.

However, the review identified **two Critical (Severity 1)** and **two High (Severity 2)** governance gaps that must be remediated before onboarding real sales data for Apex Specialty Commerce:
1. **Critical Gap C1:** Watermark promotion is currently decoupled from database persisted row counts; promotion does not verify that records in the PostgreSQL `sales` table match the manifest claims.
2. **Critical Gap C2:** The trusted key registry ([`ManifestKeyRegistry`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py#L52-L130)) is in-memory only, lacking database persistence, encryption at rest, and cross-worker synchronization.
3. **High Gap H1:** Source-close corroborating evidence is currently optional in `verify_and_ingest_manifest` and self-reported by the uploader rather than authenticated directly against an upstream ERP/POS endpoint.
4. **High Gap H2:** The `synthetic_fixture` provenance type is accepted unconditionally by `WatermarkService` without checking environment flags, risking synthetic data contamination in pilot evaluation.

---

## 2. Governance Findings Classified by Severity

| ID | Severity | Category | Finding Summary | Remediation Required Before Pilot |
| :---: | :---: | :--- | :--- | :--- |
| **C1** | **CRITICAL** | Watermark Promotion | `promote_provisional_watermark` promotes watermarks without verifying that transactions were successfully persisted in the PostgreSQL `sales` table. | Add mandatory DB-level reconciliation query checking `SELECT count(*), sum(total_amount)` in `sales` before promotion. |
| **C2** | **CRITICAL** | Key Management | `ManifestKeyRegistry` stores trusted keys in an in-memory dictionary; keys are lost on process restart and not shared across Uvicorn workers. | Create persistent `tenant_trusted_keys` database table with Alembic migration and encrypted key storage (or KMS integration). |
| **H1** | **HIGH** | Source Independence | `source_close_evidence` is optional in `verify_and_ingest_manifest`. When supplied, it is passed by the same uploader rather than directly authenticated against the source ERP. | Enforce mandatory independent close reports for production/pilot tenants; implement direct upstream API connector or signed GL certificates. |
| **H2** | **HIGH** | Provenance Quarantine | `WatermarkService` allows `provenance_type="synthetic_fixture"` to produce `verified_complete` watermarks without environment restrictions. | Enforce environment guard: reject `synthetic_fixture` provenance in production; prevent `CadenceSafetyGate` from activating actionable tiers on synthetic provenance. |
| **M1** | **MEDIUM** | Signer Authorization | When `calling_user_id` is omitted (`None`), `authorize_signer` does not verify caller identity against `attested_by_user_id`. | Make `calling_user_id` mandatory in `verify_and_ingest_manifest` and enforce authenticated dependency injection in all routers. |
| **M2** | **MEDIUM** | Audit Persistence | Manifest submissions are stored only as JSON metadata on watermarks; there is no first-class `manifest_submissions` database table. | Add `manifest_submissions` table with unique constraint on `manifest_id` and full submission audit trail. |
| **L1** | **INFORMATIONAL** | Action Separation | `CadenceActionGate` strictly fails closed on automated callers (`BLOCKED_AUTOMATION_PROHIBITED`) and requires approved human `DecisionRecord`. Zero marketing dispatch adapters exist. | Maintain existing human-review-only architecture; continue prohibition of automated marketing integrations. |
| **L2** | **INFORMATIONAL** | Cryptographic Contract | RFC 8785 deterministic canonicalization strictly binds all 21 manifest claim fields and eliminates signature malleability. | Architecture verified sound; maintain Ed25519/HMAC-SHA256 signature verification. |

---

## 3. Detailed Review Area Analysis

### 3.1 Requirement 1: Source-Evidence Independence & Self-Attestation Limits

#### Analysis of Current Code
In [`backend/app/services/manifest_service.py`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py#L422):
```python
def verify_and_ingest_manifest(
    cls,
    session: Session,
    manifest: PeriodCloseManifest,
    file_bytes: bytes,
    calling_user_id: str | None = None,
    source_close_evidence: dict[str, Any] | None = None,
    promote_immediately_if_verified: bool = False,
) -> ManifestProcessingResult:
    ...
    # 4b. Reconcile against independent source-close evidence if supplied
    source_evidence_matched = True
    if source_close_evidence:
        rep_count = source_close_evidence.get("reported_transaction_count")
        ...
```

#### Governance Investigation Evidence
Executing [`scratch/phase1i3_governance_investigation.py`](file:///C:/Users/rizvi/nexus/scratch/phase1i3_governance_investigation.py) confirmed:
1. When `source_close_evidence` is omitted (`None`), `source_evidence_matched` defaults to `True`. The manifest succeeds and creates a provisional watermark based solely on the uploaded file and uploader attestation (`req1_source_evidence_optional: is_valid=True`).
2. The `source_close_evidence` dictionary is currently supplied by the caller in the same request payload. If a user generates a CSV export and manually crafts a matching JSON object, the system accepts it as "corroborating evidence."

#### Defensible Evidentiary Limits
- **What matching totals prove:** They prove internal mathematical consistency between the uploaded tabular rows and the manifest metadata.
- **What matching totals DO NOT prove:** They do not prove that the upstream source platform (e.g. NetSuite, Shopify, or local POS) did not fail to sync offline transactions, drop webhooks, or omit pending batch payments prior to running the export.
- **Remediation Required:**
  1. Make `source_close_evidence` strictly mandatory for non-test provenance.
  2. For controlled pilot tenants, fetch the source-close report directly via an authenticated upstream API integration (e.g. NetSuite SuiteTalk or Shopify Financial Close API) rather than relying on uploader-provided JSON.

---

### 3.2 Requirement 2: Authorization and Key Management

#### Analysis of Signer Authorization
[`ManifestService.authorize_signer`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py#L211-L262) verifies:
1. The business workspace exists and is active.
2. The user is an active member of the owning organization with an `'owner'` or `'admin'` role.
3. If `calling_user_id` is supplied, it verifies that `attested_by_user_id == calling_user_id`.

*Finding M1:* If an API endpoint calls `verify_and_ingest_manifest` without passing `calling_user_id`, any active admin user's ID could be supplied in the manifest payload without caller-identity verification.

#### Analysis of Key Management & Canonicalization
- **Canonicalization (RFC 8785):** [`PeriodCloseManifest.get_canonical_bytes`](file:///C:/Users/rizvi/nexus/backend/app/schemas/manifest.py#L196-L201) implements deterministic UTF-8 canonical serialization using `sort_keys=True`, compact separators `(",", ":")`, fixed-point decimal monetary representations (`.2f`), ISO-8601 UTC timestamps, and signature-hex exclusion. Any modification of any claim alters the canonical bytes and causes Ed25519 verification to fail ([`test_gov_caller_authorization_enforced`](file:///C:/Users/rizvi/nexus/backend/tests/test_readiness_governance_phase1i3.py#L125)).
- **Ephemeral Keystore (Finding C2):** [`ManifestKeyRegistry`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py#L52-L130) maintains trusted keys in a class-level dictionary `_registry: dict[tuple[str, str], TrustedKeyEntry] = {}`. In a production multi-worker deployment (e.g. Uvicorn with multiple workers or Kubernetes pods), key registrations in one worker are invisible to others, and all keys are wiped on process restart.

---

### 3.3 Requirement 3: Watermark Promotion and Recovery

#### Decoupling of Watermark Promotion from Persisted Rows (Finding C1)
Inspection of [`WatermarkService.promote_provisional_watermark`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L295-L350) revealed:
```python
@classmethod
def promote_provisional_watermark(
    cls,
    session: Session,
    business_id: str,
    watermark_id: str,
    verification_job_id: str | None = None,
    audit_metadata: dict[str, Any] | None = None,
) -> TenantIngestionWatermark:
```
The method verifies that the watermark exists, belongs to `business_id`, is active, and is currently `"provisional"`. It then immediately transitions the status to `"verified"`.

**Critical Vulnerability Demonstrated in Investigation:**
In [`scratch/phase1i3_governance_investigation.py`](file:///C:/Users/rizvi/nexus/scratch/phase1i3_governance_investigation.py#L160-L175):
- A provisional watermark was created for a manifest expecting 2 sales rows totaling \$200.00.
- Exactly **0 sales rows** were inserted into the PostgreSQL `sales` table.
- `promote_provisional_watermark` was invoked. It returned `verification_status="verified"` with exit code 0!
- The tenant was left with an active, certified completeness watermark through 2026-06-30 despite having zero persisted sales in the database.

#### Invalidation & Recovery Verification
The investigation verified that once a watermark is verified, failure recovery and late arrivals behave correctly:
1. **Backfill Detection:** [`WatermarkService.detect_backfill_and_handle`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L653) detects any transaction dated $\le T_{\text{watermark}}$ and marks active watermarks as `"invalidated"`.
2. **Effective Watermark Safety:** Once invalidated, [`WatermarkService.get_effective_tenant_watermark`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L450) produces `status="invalidated"` and `is_verified=False`.
3. **Safety Gate Fail-Closed:** [`CadenceSafetyGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py#L446) returns `DIAGNOSTIC_ONLY` with `reason_code=INVALIDATED_WATERMARK`.
4. **Idempotency:** Re-submitting the identical manifest produces an idempotent return of the existing active watermark without creating duplicate rows, respecting the partial unique index `uq_tenant_watermarks_active_source`.

---

### 3.4 Requirement 4: Separation of Analytics and Consequential Actions

#### Architectural Tracing from `ACTIONABLE` to Downstream Interventions
A code census was conducted across all backend services, API endpoints, and database models:
1. **Analytics Endpoint Layer:** [`backend/app/api/v1/endpoints/analytics.py`](file:///C:/Users/rizvi/nexus/backend/app/api/v1/endpoints/analytics.py) surfaces cadence risk tiers (`low_risk`, `medium_risk`, `high_risk`) accompanied by mandatory non-actionable disclaimers and the [`CadenceSafetyVerdict`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py#L95) object.
2. **Absence of Autonomous Action Dispatchers:** The repository contains **zero marketing automation adapters**, zero email delivery clients (SendGrid/Mailgun), and zero discount generation cron jobs.
3. **Application Action Boundary:** When an operational action is attempted, [`CadenceActionGate.evaluate_action_eligibility`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py#L655-L771) enforces strict human review:
   - Automated callers (`is_automated_caller=True` or actor IDs containing `system`, `bot`, `auto`, `cron`, `agent`) are rejected unconditionally with `BLOCKED_AUTOMATION_PROHIBITED`.
   - Any intervention requires an approved [`DecisionRecord`](file:///C:/Users/rizvi/nexus/backend/app/models/history.py) with `status == "APPROVED"` signed off by an authenticated human reviewer.
   - Tested and verified in [`test_gov_consequential_action_boundary_blocks_automation`](file:///C:/Users/rizvi/nexus/backend/tests/test_readiness_governance_phase1i3.py#L190).

---

### 3.5 Requirement 5: Synthetic / Real Provenance Separation

#### Provenance Types & Environment Isolation (Finding H2)
In [`backend/app/services/watermark_service.py`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L29-L36):
`ALLOWED_PROVENANCE_TYPES` includes `"synthetic_fixture"`.

**Demonstrated Gap in Investigation:**
1. A watermark was created with `provenance_type="synthetic_fixture"` and `verification_status="verified"`.
2. [`WatermarkService.get_effective_tenant_watermark`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L450) returned `status="verified_complete"` and `is_verified=True`.
3. [`CadenceSafetyGate.evaluate_tenant_safety`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py#L282) does not inspect `provenance_type`; it accepted the watermark and evaluated safety based solely on the boundary date.
4. **Risk:** If a test script or developer executes a synthetic fixture rehearsal against a production or pilot database, a synthetic watermark could inadvertently activate `ACTIONABLE` cadence metrics for a real customer.

---

### 3.6 Requirement 6: Operational Readiness & Governance Framework

Before onboarding a real pilot tenant, the following standard operating procedures (SOPs) must be implemented:

```mermaid
flowchart TD
    subgraph Pre-Onboarding ["1. Signer Onboarding & Key Provisioning"]
        A[Tenant Executive / Controller] -->|Identity Verification| B[Security Admin]
        B -->|Generate Tenant Keypair| C[AWS KMS / Vault]
        B -->|Register Key ID & Metadata| D[(tenant_trusted_keys)]
    end

    subgraph PeriodClose ["2. Period-Close Submission"]
        E[ERP / POS System] -->|Automated Export| F[Raw CSV Archive]
        E -->|Independent GL Close Summary| G[GL Settlement Statement]
        A -->|Sign Manifest with Private Key| H[Signed PeriodCloseManifest]
    end

    subgraph IngestionVerification ["3. NEXUS Ingestion & Verification"]
        H & F & G --> I[ManifestService.verify_and_ingest_manifest]
        I -->|Verify SHA-256 & Signature| J{Valid & Authorized?}
        J -->|No| K[Reject Batch & Log Security Alert]
        J -->|Yes| L[DataGateway Ingests Sales]
        L --> M[PostgreSQL sales Table]
        M --> N{DB Row & Sum Reconciliation}
        N -->|Mismatch| O[Abort & Quarantine IngestionJob]
        N -->|Match| P[Watermark Promoted to Verified]
    end

    subgraph DownstreamGovernance ["4. Downstream Human Governance"]
        P --> Q[CadenceSafetyGate: ACTIONABLE]
        Q --> R[Reviewer UI: Cadence Risk Tiers]
        R --> S{Consequential Action?}
        S -->|Automated Bot| T[BLOCKED: Automation Prohibited]
        S -->|Human DecisionRecord APPROVED| U[Authorized Controlled Intervention]
    end
```

#### RACI Governance Matrix
| Role | Responsibility |
| :--- | :--- |
| **Finance Controller (Signer)** | Signs canonical manifest; attests period close; provides independent GL close summary. |
| **Security Administrator** | Provisions trusted key in KMS/DB; manages rotation; handles revocation if key is compromised. |
| **Data Platform Engineer** | Monitors ingestion jobs; investigates checksum or row mismatches; verifies sequence integrity. |
| **Customer Success Reviewer** | Reviews cadence risk tiers in UI; conducts manual customer outreach; creates `DecisionRecord`. |
| **NEXUS Safety Gate Engine** | Automated fail-closed gatekeeper; validates signatures; enforces human-in-the-loop boundaries. |

---

## 4. Remediation Plan Required Before Real-Source Onboarding

To resolve the 4 primary findings before controlled pilot onboarding:

### Remediation Step 1: Database Row-Level Watermark Promotion Check (Resolves C1)
Update `WatermarkService.promote_provisional_watermark` or `ManifestService`:
```python
# Mandatory Pre-Promotion Database Invariant Check
actual_sales_stmt = select(
    func.count(Sale.id),
    func.coalesce(func.sum(Sale.total_amount), 0)
).where(
    Sale.business_id == business_id,
    Sale.transaction_date >= manifest.period_start,
    Sale.transaction_date <= manifest.period_end,
    Sale.status.in_(manifest.reconciliation.eligible_status_allowlist)
)
db_count, db_gross = session.execute(actual_sales_stmt).first()

if db_count != manifest.reconciliation.expected_sales_row_count:
    raise ValueError(f"Cannot promote watermark: database contains {db_count} persisted sales rows, manifest expected {manifest.reconciliation.expected_sales_row_count}.")
if abs(Decimal(str(db_gross)) - manifest.reconciliation.expected_gross_total_amount) > Decimal("0.01"):
    raise ValueError(f"Cannot promote watermark: database gross sum ({db_gross}) does not match manifest ({manifest.reconciliation.expected_gross_total_amount}).")
```

### Remediation Step 2: Persistent Trusted Key Storage Table (Resolves C2)
Create Alembic migration `018_tenant_trusted_keys`:
- Table `tenant_trusted_keys`: `id`, `business_id`, `key_id`, `algorithm`, `public_key_pem`, `status`, `allowed_roles`, `registered_at`, `expires_at`, `revoked_reason`.
- Update `ManifestKeyRegistry` to query `tenant_trusted_keys` with DB caching.

### Remediation Step 3: Mandatory Upstream Evidence Validation (Resolves H1)
- Make `source_close_evidence` non-optional in production environments.
- Add signature or API verification for external ERP settlement statements.

### Remediation Step 4: Quarantine Synthetic Provenance (Resolves H2)
- In `CadenceSafetyGate.evaluate_tenant_safety`:
  ```python
  if effective_wm.provenance_type == "synthetic_fixture" and not settings.ALLOW_SYNTHETIC_PILOT_EVALUATION:
      return CadenceSafetyVerdict(
          eligibility_status=CadenceEligibilityStatus.DIAGNOSTIC_ONLY,
          reason_code=SafetyReasonCode.SYNTHETIC_PROVENANCE_PROHIBITED,
          explanation="Synthetic test fixtures cannot be used to certify pilot tenant completeness.",
          ...
      )
  ```

---

## 5. Explicit Go / No-Go Criteria for Controlled Pilot

| Governance Milestone | Criterion | Status | Gate Decision |
| :--- | :--- | :---: | :---: |
| **G1: Cryptographic Schema Contract** | RFC 8785 canonicalization & Ed25519 signature binding verified. | **VERIFIED** | **GO** |
| **G2: Downstream Safety Gates** | `CadenceSafetyGate` & `CadenceActionGate` fail closed; automation prohibited. | **VERIFIED** | **GO** |
| **G3: Staging Data Isolation** | Apex Specialty Commerce 100% unmodified; 0 watermarks; 0 sequence drift. | **VERIFIED** | **GO** |
| **G4: Ingestion DB Row Reconciliation** | Watermark promotion requires persisted `sales` count/sum verification (C1). | **PENDING** | **NO-GO (Blocker)** |
| **G5: Persistent Trusted Keystore** | Persistent `tenant_trusted_keys` DB table implemented (C2). | **PENDING** | **NO-GO (Blocker)** |
| **G6: Upstream Source Integration** | Real ERP/POS source connected with direct API close corroboration (H1). | **PENDING** | **NO-GO (Blocker)** |
| **G7: Synthetic Quarantine** | `synthetic_fixture` provenance rejected for real pilot evaluation (H2). | **PENDING** | **NO-GO (Blocker)** |

---

## 6. Verification Test Execution & Command Evidence

All 9 test suites across customer analytics, watermark lifecycle, gateway resolution, manifest verification, and governance review were executed against Python 3.13:

```powershell
$env:DEBUG = 'false'; & "C:\Users\rizvi\anaconda3\python.exe" -m pytest `
  backend/tests/test_data_gateway_customer_resolution.py `
  backend/tests/test_tenant_scoped_customer_identity.py `
  backend/tests/test_analytics_cadence_safety_gates.py `
  backend/tests/test_analytics_watermark.py `
  backend/tests/test_analytics_customer_readiness.py `
  backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py `
  backend/tests/test_signed_period_close_manifest.py `
  backend/tests/test_staging_period_close_rehearsal_phase1i2.py `
  backend/tests/test_readiness_governance_phase1i3.py -v
```

### Result: **105 passed, 1 warning in 8.57s** (100% pass rate)

### Persisted Artifacts:
- Governance Investigation Script: [`scratch/phase1i3_governance_investigation.py`](file:///C:/Users/rizvi/nexus/scratch/phase1i3_governance_investigation.py)
- Governance Investigation JSON Evidence: [`scratch/phase1i3_governance_investigation.json`](file:///C:/Users/rizvi/nexus/scratch/phase1i3_governance_investigation.json)
- Governance Pytest Suite: [`backend/tests/test_readiness_governance_phase1i3.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_readiness_governance_phase1i3.py)
- Live Staging Audit Script: [`scratch/verify_staging_post_rehearsal.py`](file:///C:/Users/rizvi/nexus/scratch/verify_staging_post_rehearsal.py)

