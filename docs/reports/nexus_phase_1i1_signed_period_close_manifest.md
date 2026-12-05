# NEXUS Phase 1I.1 — Signed Period-Close Manifest Engine Report

**Date:** 2026-10-30  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Staging Database:** `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Target Tenant Invariant:** `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`) — **STRICTLY UNMODIFIED & UNWATERMARKED**  
**Component Implemented:** Signed Period-Close Manifest Engine ([`backend/app/schemas/manifest.py`](file:///C:/Users/rizvi/nexus/backend/app/schemas/manifest.py) & [`backend/app/services/manifest_service.py`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py))  
**Regression Census:** **90 passed in 8.64s** (11 new tests, 0 failures)  
**Author:** Antigravity (Advanced Agentic Coding)

---

## 1. Executive Summary

Phase 1I.1 designed and implemented a secure, cryptographically verifiable, and auditable **Signed Period-Close Manifest Engine** for NEXUS. This engine establishes a defensible mechanism to ingest and certify a tenant's source-completeness boundary only when:
1. File cryptographic integrity (SHA-256) matches the declared export hash.
2. An authorized human attester (`owner` or `admin`) signs the canonical manifest using a pre-registered trusted key (Ed25519 or HMAC-SHA256).
3. Independent tabular reconciliation confirms exact row counts and gross monetary totals across eligible commercial statuses.
4. All transactions fall strictly within the declared temporal period $[T_{\text{start}}, T_{\text{end}}]$.
5. Complete audit telemetry is recorded in the ingestion watermark ledger.

### Safety Invariants & Guardrails Strictly Preserved:
- **Zero Watermarks for Apex Specialty Commerce:** In accordance with the project charter, no watermark was registered or activated for Apex (`ab044b1a-835a-4a38-bf45-62fe38624151`). Apex remains strictly `diagnostic_only` with `reason_code = "MISSING_WATERMARK"`.
- **No Certification of Unverified Data:** The historical benchmark CSV (`data/sample/sales.csv`) was **not certified as complete**.
- **No Administrative Backdoors:** Untrusted uploaders cannot supply public keys, bypass role checks, or self-promote watermarks to verified.
- **Fail-Closed by Design:** Any signature mismatch, revoked key, checksum discrepancy, out-of-period transaction, or row/revenue deviation aborts the verification immediately.

---

## 2. Threat Model Review of Upload and Watermark Paths

Prior to implementation, an exhaustive threat model review was performed on the existing Data Gateway and Watermark subsystems:

| Threat Vector | Attack Scenario | Implemented Mitigation in Phase 1I.1 |
| :--- | :--- | :--- |
| **T1: In-Transit File Tampering** | Adversary intercepts or modifies CSV payload after period close. | Recomputes raw byte SHA-256; rejects payload if not identical to signed `file_sha256`. |
| **T2: Manifest Forgery & Metadata Tampering** | Adversary alters `period_end`, row counts, or revenue totals in the manifest JSON. | Deterministic Canonicalization (RFC 8785) and cryptographic signature verification over canonical bytes. |
| **T3: Untrusted Public Key Injection** | Uploader includes their own public key to forge a valid signature. | [`ManifestKeyRegistry`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py#L42-L130) checks keys against server-side pre-registered tenant keystore. Uploader-supplied keys are strictly rejected. |
| **T4: Cross-Tenant Manifest Replay (IDOR)** | Adversary takes a valid manifest from Tenant A and applies it to Tenant B. | Tenant `business_id` is cryptographically bound inside the signed canonical manifest; keystore isolates keys per tenant. |
| **T5: Unauthorized Signer Escalation** | Low-privilege user (`member`) attests a period close. | [`ManifestService.authorize_signer`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py#L182-L232) verifies the signer possesses `owner` or `admin` role in the tenant organization. |
| **T6: Self-Referential Validation Illusion** | System trusts expected totals simply because they match the uploaded file. | Independent parsing and tabular reconciliation verifies transaction dates fall within $[T_{\text{start}}, T_{\text{end}}]$, detects duplicates, and checks gross revenue against independent close expectations. |
| **T7: Premature Verification Promotion** | Watermark immediately activates as `verified_complete`. | Watermark is recorded as `provisional`. Promotion to `verified` requires full file ingestion and zero relational errors. |
| **T8: Late-Arriving Sales / Backfills** | Historical sales are ingested after period certification. | [`detect_backfill_and_handle`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L653) detects transactions $\le T_{\text{watermark}}$ and automatically invalidates the active watermark. |

---

## 3. Workstream A — Manifest Contract Specification

The manifest schema is formally implemented in [`backend/app/schemas/manifest.py`](file:///C:/Users/rizvi/nexus/backend/app/schemas/manifest.py) using Pydantic v2:

### 3.1 Schema Definition
```python
class PeriodCloseManifest(BaseModel):
    schema_version: str = "1.0"
    manifest_id: str                      # Unique manifest UUID
    business_id: str                      # Target tenant UUID (36 chars)
    source_id: str = "default"            # Source identifier (e.g. pos, ecommerce)
    batch_id: str                         # Unique source export batch ID
    provenance_type: str                  # accounting_period_close or batch_file
    period_start: datetime                # ISO-8601 UTC (>= year 2000)
    period_end: datetime                  # ISO-8601 UTC (complete_through_dt boundary)
    source_export_id: str | None          # External export run reference
    export_completed_at: datetime | None  # Timestamp export completed
    file_name: str                        # File name (e.g. sales_2026Q2.csv)
    file_sha256: str                      # 64-character lowercase hex SHA-256
    reconciliation: ReconciliationTotals   # expected_sales_row_count, expected_gross_total_amount
    attestation: ManifestAttestation      # attested_by_user_id, attester_role, statement
    signature: ManifestSignature          # algorithm (ed25519/hmac-sha256), key_id, signature_hex
```

### 3.2 Canonical Representation (RFC 8785 Compatible)
To eliminate signature malleability caused by JSON key order, whitespace formatting, or numeric representation, [`PeriodCloseManifest.get_canonical_bytes`](file:///C:/Users/rizvi/nexus/backend/app/schemas/manifest.py#L207-L211) generates a deterministic canonical byte sequence:
1. Omits `signature.signature_hex` to prevent circular dependencies.
2. Formats all datetimes as strict ISO-8601 UTC: `YYYY-MM-DDTHH:MM:SSZ`.
3. Normalizes monetary decimals to fixed 2-decimal strings: `f"{d:.2f}"`.
4. Sorts all dictionary keys lexicographically.
5. Serializes with compact separators `(',', ':')` without whitespace.

---

## 4. Workstream B — Cryptographic Integrity & Authorization

Implemented in [`backend/app/services/manifest_service.py`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py):

### 4.1 Cryptographic Algorithms
- **Primary Algorithm: `ed25519` (Asymmetric):** Implemented via `cryptography.hazmat.primitives.asymmetric.ed25519`. The tenant or finance controller signs with their private key; NEXUS verifies using the registered public key.
- **Secondary Algorithm: `hmac-sha256` (Symmetric):** Implemented via `hmac` with constant-time comparison `hmac.compare_digest` for automated system-to-system batch pipelines.

### 4.2 Trusted Key Registry (`ManifestKeyRegistry`)
- Keys are registered on a strict `(business_id, key_id)` boundary.
- Supports lifecycle states: `active`, `revoked`, `expired`.
- Key rotation is supported by registering a new `key_id` and revoking or expiring the prior `key_id`.
- Rejects any key not explicitly registered for the tenant.

### 4.3 Tenant Authorization & IDOR Defense
- `ManifestService.authorize_signer` executes strict database checks:
  1. Resolves `Business` by `business_id`.
  2. Resolves `UserIdentity` by `attested_by_user_id`.
  3. Queries `OrganizationMembership` linking the user to `business.organization_id`.
  4. Requires `membership.role in ('owner', 'admin')`. Non-administrative members (`member`) are rejected with `PermissionError`.

---

## 5. Workstream C — File Integrity & Independent Reconciliation Engine

Implemented in `ManifestService.reconcile_file_content`:

1. **SHA-256 Raw Checksum Validation:**
   The file bytes received by the server are hashed before parsing:
   $$\text{computed\_sha256} = \text{SHA256}(\text{received\_bytes})$$
   If $\text{computed\_sha256} \ne \text{manifest.file\_sha256}$, the request fails closed immediately.
2. **Row Count Audit:**
   The CSV is parsed row-by-row; the exact number of transaction rows is compared against `expected_sales_row_count`.
3. **Period Boundary Constraint:**
   Every row's `transaction_date` is parsed to UTC and asserted to fall within the declared period:
   $$\text{period\_start} \le \text{transaction\_date} \le \text{period\_end}$$
   Any transaction dated before `period_start` or after `period_end` generates a hard reconciliation error.
4. **Gross Monetary Reconciliation:**
   The engine aggregates `total_amount` for transactions whose status is in `eligible_status_allowlist` (default `['completed', 'shipped']`). Non-eligible orders (`refunded`, `cancelled`, `pending`) are tracked separately. The calculated gross sum is compared against `expected_gross_total_amount` within a $\$0.01$ rounding tolerance.
5. **Duplicate Transaction Detection:**
   Tracks seen `transaction_number` / `id` values; duplicate transactions within the batch are flagged as discrepancies.

---

## 6. Workstream D — Watermark Lifecycle Integration

When verification succeeds:
1. **Provisional Watermark Recorded:**
   [`WatermarkService.record_watermark`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L189) records an active watermark with `verification_status = "provisional"` and `provenance_type = "accounting_period_close"`.
   - `complete_through_dt` is set to `manifest.period_end`.
   - `metadata_json` stores an immutable audit ledger: `manifest_id`, `batch_id`, `file_sha256`, `signer_id`, and `reconciliation_summary`.
2. **Gated Pilot Protection:**
   Because the watermark is `provisional`, [`CadenceSafetyGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py) blocks actionable pilot certification, holding the tenant in `diagnostic_only` (`reason_code = "PROVISIONAL_WATERMARK"`).
3. **Promotion to Verified:**
   Once downstream relational ingestion completes with zero foreign-key errors, [`promote_provisional_watermark`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L295) transitions the status to `verified`.
4. **Backfill Invalidation:**
   If subsequent sales data is ingested with $\text{transaction\_date} \le \text{period\_end}$, [`detect_backfill_and_handle`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L653) invalidates the watermark, reverting the tenant to `diagnostic_only`.

---

## 7. Workstream E — Automated Test Suite Census

A comprehensive test suite was implemented in [`backend/tests/test_signed_period_close_manifest.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_signed_period_close_manifest.py):

| Test Case Name | Objective / Scenario Covered | Result |
| :--- | :--- | :---: |
| `test_valid_signed_manifest_and_provisional_watermark` | Valid signed manifest with Ed25519 signature & reconciliation. | **PASSED** |
| `test_tampered_file_checksum_mismatch` | Modifying file bytes after signing rejected via SHA-256 mismatch. | **PASSED** |
| `test_invalid_signature_and_untrusted_key` | Signature with wrong key or untrusted key ID fails closed. | **PASSED** |
| `test_revoked_key_rejection` | Revoked key in registry cannot be used to verify manifests. | **PASSED** |
| `test_cross_tenant_manifest_isolation` | Tenant B cannot use Tenant A's key or manifest. | **PASSED** |
| `test_unauthorized_signer_role_rejection` | Non-admin/non-owner (`member`) cannot attest period close. | **PASSED** |
| `test_row_count_and_gross_sum_mismatch` | Row count or gross sum deviation fails closed. | **PASSED** |
| `test_transaction_date_outside_period_bounds` | Transaction dated outside $[T_{\text{start}}, T_{\text{end}}]$ caught and rejected. | **PASSED** |
| `test_duplicate_transactions_and_refund_reconciliation` | Duplicate transaction IDs detected; refunds properly isolated. | **PASSED** |
| `test_watermark_promotion_and_backfill_invalidation` | Promotion to verified, followed by late-arrival backfill invalidation. | **PASSED** |
| `test_apex_tenant_remains_unwatermarked_and_diagnostic_only` | Hard assertion that Apex remains unwatermarked and diagnostic-only. | **PASSED** |

### Complete Regression Suite Results:
```powershell
$env:DEBUG = 'false'; pytest backend/tests/test_data_gateway_customer_resolution.py \
                             backend/tests/test_tenant_scoped_customer_identity.py \
                             backend/tests/test_analytics_cadence_safety_gates.py \
                             backend/tests/test_analytics_watermark.py \
                             backend/tests/test_analytics_customer_readiness.py \
                             backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py \
                             backend/tests/test_signed_period_close_manifest.py -v
```
**Results:** **90 passed, 0 failures in 8.64s**.

---

## 8. Apex Staging Invariant Guard

A direct query against `nexus_staging_db` on `127.0.0.1:5433` verified that target tenant **Apex Specialty Commerce** was completely untouched by Phase 1I.1 development:

| Metric / Safety Gate | Pre-Implementation | Post-Implementation | Status |
| :--- | :---: | :---: | :---: |
| **Registered Customers** | 1,000 | 1,000 | **UNMODIFIED** |
| **Total Sales Records** | 3,500 | 3,500 | **UNMODIFIED** |
| **Total Sale Items** | 11,221 | 11,221 | **UNMODIFIED** |
| **Active Watermarks** | 0 | 0 | **ZERO (Unwatermarked)** |
| **Historical Watermarks** | 0 | 0 | **ZERO (Unwatermarked)** |
| **Cadence Safety Status** | `diagnostic_only` | `diagnostic_only` | **PROTECTED** |
| **Safety Reason Code** | `MISSING_WATERMARK` | `MISSING_WATERMARK` | **IDENTICAL** |

---

## 9. Remaining Operational Prerequisites

Before Apex Specialty Commerce (or any production tenant) can establish an authoritative completeness boundary and become pilot-eligible, the following operational requirements must be satisfied:

1. **Trusted Key Provisioning:** A dedicated asymmetric signing keypair (Ed25519) must be generated for the tenant and the public key pre-registered in the tenant's trusted keystore.
2. **Independent Source Financial Close Statement:** An authoritative accounting period close statement (e.g. general ledger close report, bank settlement summary, or ERP close attestation) verifying gross revenue and transaction count must be obtained.
3. **Authenticated Administrative User:** A designated human business owner or finance controller must execute the attestation using their authenticated credentials.
4. **Phase 1I.2 Staging Rehearsal:** A formal end-to-end certification rehearsal must be executed using the signed manifest engine before any customer pilot is authorized.

