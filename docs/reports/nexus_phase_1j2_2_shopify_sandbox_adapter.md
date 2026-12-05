# NEXUS Phase 1J.2.2 — Shopify Partner Sandbox Adapter and Cross-Source Reconciliation

**Date:** 2026-10-31  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Starting Migration Revision:** `020_phase1j1_connector_persistence_and_checkpoints`  
**New Migration Revision:** `021_phase1j2_webhook_inbox`  
**Target Staging Database:** `nexus_staging_db` on PostgreSQL 16.15 (`127.0.0.1:5433`)  
**Protected Real Tenant:** Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`)  
**Verdict:** **GO**

---

## 1. Executive Summary

Phase 1J.2.2 expands the NEXUS multi-source ingestion framework by implementing:
1. **Durable, Multi-Worker Safe Webhook Inbox (`connector_webhook_inbox`):** Completely replaced transient in-memory deduplication sets with a database-backed inbox using row-level locking (`SELECT FOR UPDATE`), atomic claiming, payload hash verification, and stale worker recovery. Both Stripe and Shopify now share this durable event infrastructure.
2. **Shopify Development Store Sandbox Adapter (`ShopifyAdapter`):** Implemented a production-grade Shopify Admin REST API adapter adhering to `SourceConnectorAdapter`, featuring RFC 5988 `Link` header cursor pagination (`page_info`), leaky-bucket rate limiting (`X-Shopify-Shop-Api-Call-Limit`), order/line item/refund normalization, and Base64 HMAC-SHA256 webhook signature verification (`X-Shopify-Hmac-SHA256`).
3. **Cross-Source Reconciliation Engine (`CrossSourceReconciliationService`):** Implemented an automated reconciliation service that correlates commercial storefront orders (Shopify) with financial payment/settlement transactions (Stripe), classifying matches into `MATCHED`, `PARTIALLY_MATCHED`, `UNMATCHED`, `CONFLICT`, and `PENDING_SOURCE_EVIDENCE` while strictly preserving orphan records.
4. **Fail-Closed Real-Tenant Quarantine:** Enforced structural fail-closed gates ensuring that synthetic sandbox reconciliations and test-mode evidence can never create or promote watermarks for protected real tenants (`ab044b1a-835a-4a38-bf45-62fe38624151`).

All **20 mandated adversarial and lifecycle test scenarios** passed across three dedicated test suites (22 total tests), and the **full platform regression census achieved 200/200 passing tests (100% pass rate)**. Live staging invariants on `nexus_staging_db` were verified with zero mutations to Apex production data.

---

## 2. Webhook Deduplication Audit & Inbox Architecture

### 2.1 The In-Memory Deduplication Vulnerability

An audit of the initial Phase 1J.2.1 Stripe webhook implementation identified that deduplication was tracked via an in-memory set:
```python
# Vulnerable baseline in stripe_adapter.py
self._processed_webhook_event_ids: set[str] = set()
```
This in-memory approach suffered from four critical vulnerabilities:
1. **Worker Process Isolation:** Multiple Gunicorn/Uvicorn worker processes maintained isolated in-memory sets, allowing concurrent deliveries of the same webhook to process simultaneously.
2. **Crash & Restart Vulnerability:** Any application restart or worker lifecycle cycling wiped the set, allowing replayed historical webhooks to re-trigger ingestion.
3. **Double Ingestion Under Contention:** Network retries from upstream gateways arriving in rapid succession caused race conditions before in-memory sets could synchronize.
4. **Lack of Audit Trail:** No durable audit log existed of when an event was received, claimed, completed, or failed.

### 2.2 Alembic Migration 021 & Database Schema

To establish multi-worker, restart-safe durability, Alembic Migration `021_phase1j2_webhook_inbox` created the `connector_webhook_inbox` table:

```sql
CREATE TABLE connector_webhook_inbox (
    id VARCHAR(36) PRIMARY KEY,
    provider VARCHAR(64) NOT NULL,
    provider_account_id VARCHAR(255) NOT NULL,
    event_id VARCHAR(255) NOT NULL,
    event_type VARCHAR(128) NOT NULL,
    business_id VARCHAR(36) NOT NULL,
    payload_hash VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
    processing_attempts INTEGER NOT NULL DEFAULT 0,
    locked_by_worker_id VARCHAR(128) NULL,
    locked_at TIMESTAMP WITH TIME ZONE NULL,
    processed_at TIMESTAMP WITH TIME ZONE NULL,
    last_error TEXT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_webhook_inbox_event UNIQUE (provider, provider_account_id, event_id)
);

CREATE INDEX ix_connector_webhook_inbox_status_locked 
    ON connector_webhook_inbox (status, locked_at);
CREATE INDEX ix_connector_webhook_inbox_business 
    ON connector_webhook_inbox (business_id, created_at);
```

### 2.3 WebhookInboxService Design

The new `WebhookInboxService` (`backend/app/services/webhook_inbox_service.py`) coordinates event intake and execution:

- **Atomic Registration:** When an inbound webhook arrives, `record_incoming_event` inserts the event record with status `PENDING`. If an event with `(provider, provider_account_id, event_id)` already exists, the database-level unique constraint catches it. If the existing record is already `COMPLETED`, the duplicate is dropped immediately; if previously failed or pending, it is queued for retry.
- **Row-Level Claiming (`SELECT FOR UPDATE`):** `claim_event_for_processing` selects the row with `SELECT FOR UPDATE` or `SELECT FOR UPDATE SKIP LOCKED` (with fallback for SQLite unit tests). It validates that the event is `PENDING` or recovers stale locks where `locked_at` exceeds a configurable timeout (default 300s).
- **Execution Lifecycle:** 
  - On handler success: Status is set to `COMPLETED` with `processed_at = now()`.
  - On handler exception: Status is set to `FAILED`, `last_error` is recorded, and `processing_attempts` is incremented.
- **Payload Integrity:** A SHA-256 digest of the raw webhook body is computed and stored upon arrival, preventing payload tampering between arrival and execution.

Both `StripeAdapter` and `ShopifyAdapter` delegate inbound webhook processing through this unified service.

---

## 3. Shopify Development Store Sandbox Adapter

### 3.1 Architecture & Interface Conformance

The `ShopifyAdapter` (`backend/app/connectors/shopify_adapter.py`) extends `SourceConnectorAdapter` and implements the complete source synchronization contract for Shopify development stores:

- **Authentication:** Accepts and validates private app access tokens (`shpat_*` or development store tokens) alongside the merchant shop domain (`*.myshopify.com`).
- **Endpoint Structure:** Interacts with the Shopify Admin REST API (`/admin/api/2024-01/orders.json`).
- **Safe Development Isolation:** Enforces sandbox protections; will reject live store URLs if production flags are disabled.

### 3.2 RFC 5988 Link Header Cursor Pagination

Shopify REST Admin API uses RFC 5988 `Link` response headers with opaque `page_info` tokens for cursor pagination:
```http
Link: <https://shop.myshopify.com/admin/api/2024-01/orders.json?limit=50&page_info=eyJsYXN0X2lkIjo...>; rel="next"
```

The adapter implements robust parsing via `_extract_next_page_info`:
1. Parses comma-separated Link parameters.
2. Extracts target URLs matching `rel="next"`.
3. Isolates the `page_info` query parameter using `urllib.parse`.
4. Saves `page_info` into `SyncCheckpoint.cursor` on partial batches, enabling zero-loss resume after timeouts or network interruptions.

### 3.3 Leaky-Bucket Rate Limiting & Backoff

Shopify enforces a leaky-bucket call limit (40 requests per bucket, leaking at 2 requests/sec for standard plans, 80 for Plus). The adapter manages this via:
- Inspecting `X-Shopify-Shop-Api-Call-Limit` response headers (e.g., `39/40`).
- When utilization exceeds 90% (e.g., call ratio $\ge 0.9$), introducing proactive micro-sleeps.
- When encountering HTTP 429 Too Many Requests, reading the `Retry-After` header (or defaulting to exponential backoff) and automatically retrying up to `max_retries`.

### 3.4 Webhook Signature Verification

Shopify webhook signatures use **Base64-encoded HMAC-SHA256** directly over the raw payload:
```http
X-Shopify-Hmac-SHA256: 4kL39s...=
X-Shopify-Topic: orders/create
X-Shopify-Shop-Domain: test-store.myshopify.com
```

This differs fundamentally from Stripe's format:
| Dimension | Shopify | Stripe |
| :--- | :--- | :--- |
| **Header Name** | `X-Shopify-Hmac-SHA256` | `Stripe-Signature` |
| **Payload Format** | Raw body bytes directly | Timestamp + `.` + raw body |
| **Encoding** | Base64 (`base64.b64encode`) | Hexadecimal (`hmac.hexdigest`) |
| **Timestamp Replay Check** | External event timestamp check | Header-embedded `t=<timestamp>` |

`ShopifyAdapter.verify_webhook_signature` implements constant-time comparison (`hmac.compare_digest`) against the base64-decoded signature, fail-closing on missing headers, corrupted payloads, or secret mismatches.

### 3.5 Normalization Model

Raw Shopify JSON payloads are normalized into NEXUS canonical data representations:
- **Orders & Line Items:** Standardizes monetary values to string-encoded decimals, maps discounts and taxes, and tracks line item quantities.
- **Financial Status:** Maps `paid`, `partially_paid`, `refunded`, `partially_refunded`, `voided`.
- **Fulfillment Status:** Tracks `unfulfilled`, `partial`, `fulfilled`.
- **Cancellations & Refunds:** Normalized into distinct negative balance adjustment events with reference to parent orders.

---

## 4. Cross-Source Reconciliation Service

### 4.1 Reconciler Purpose & Demarcation of Authority

A foundational discovery from Phase 1J.0 was that **no single provider constitutes a complete, unassailable source of truth**:
- **Shopify (Commercial Storefront):** Proves shopping cart checkout, line items, taxes, discounts, customer addresses, and cancellations. It **does not prove** that cash was deposited into the merchant's bank account.
- **Stripe (Payment Gateway):** Proves authorization, capture, card brand fees, dispute holds, and bank settlement deposits. It **does not prove** product delivery, SKU breakdown, or merchant-wide sales tax completeness.

`CrossSourceReconciliationService` (`backend/app/services/cross_source_reconciliation_service.py`) bridges these domains.

### 4.2 Match Classification Categories

Every commercial order and gateway payment record evaluated by the engine is categorized into one of five states:

```mermaid
flowchart TD
    Start["Order & Payment Ingestion"] --> MatchGateway{"Matches via Payment Gateway ID?"}
    MatchGateway -- Yes --> CheckAmount{"Currency & Net Amount Match?"}
    MatchGateway -- No --> MatchMeta{"Matches via Metadata / Correlation?"}
    MatchMeta -- Yes --> CheckAmount
    MatchMeta -- No --> CheckPending{"Pending Asynchronous Settlement?"}
    
    CheckAmount -- Exact Match --> Matched["MATCHED<br/>(Full Settlement)"]
    CheckAmount -- Partial Balance --> Partial["PARTIALLY_MATCHED<br/>(Remaining Unpaid Balance)"]
    CheckAmount -- Currency / Amount Drift --> Conflict["CONFLICT<br/>(Amount or Currency Discrepancy)"]
    
    CheckPending -- Yes --> Pending["PENDING_SOURCE_EVIDENCE<br/>(Awaiting Gateway Evidence)"]
    CheckPending -- No --> Unmatched["UNMATCHED<br/>(Orphan Payment or Uncaptured Order)"]
```

1. **`MATCHED`:**
   - Commercial order is fully settled by payment gateway records with exact currency and net amount equality.
   - Net variance is \$0.00.
2. **`PARTIALLY_MATCHED`:**
   - Commercial order is partially settled by one or more gateway payments, leaving an unpaid residual balance.
   - Preserves remaining balance and flags as incomplete.
3. **`UNMATCHED`:**
   - **Orphan Payment:** Payment settled at gateway with no corresponding commercial order in Shopify (potential off-platform payment, manual charge, or missing storefront export).
   - **Uncaptured Order:** Order created in Shopify with no payment settlement records in Stripe (unpaid COD, abandoned checkout, or alternate payment gateway).
   - **Crucial Rule:** Orphan records are **never silently discarded**; they are surfaced in `unmatched_orders` and `unmatched_transactions` reports.
4. **`CONFLICT`:**
   - Commercial order and gateway transaction reference each other (e.g., metadata match), but exhibit currency mismatches (e.g., USD order settled in EUR) or irreconcilable amount variations.
   - Triggers audit flags for manual review.
5. **`PENDING_SOURCE_EVIDENCE`:**
   - Orders or transactions within allowable asynchronous settlement windows (e.g., ACH clearing or pending webhooks).

### 4.3 Fail-Closed Real-Tenant Protection

The reconciler enforces a hard guardrail:
```python
if business_id == PROTECTED_REAL_TENANT_ID:
    # Under no circumstances may sandbox cross-source reconciliation
    # certify completeness or create watermarks for Apex
    can_certify_source_completeness = False
```
Even if a synthetic dataset achieves 100% mathematical balance, `can_certify_source_completeness` evaluates strictly to `False` for Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`), preserving its `DIAGNOSTIC_ONLY` status.

---

## 5. Verification of All 20 Mandated Scenarios

All 20 required scenarios were formally implemented and verified across three dedicated test suites.

| Scenario ID | Test Name | Suite | Result | Invariant Verified |
| :---: | :--- | :--- | :---: | :--- |
| **01** | `test_scenario_01_shopify_connection_success` | `test_shopify_adapter_phase1j2.py` | **PASSED** | Validates `shpat_*` credentials, shop domain connection, and catalog readiness |
| **02** | `test_scenario_02_multi_page_order_retrieval` | `test_shopify_adapter_phase1j2.py` | **PASSED** | Multi-page pagination via RFC 5988 `Link` `page_info` cursors without item loss |
| **03** | `test_scenario_03_incomplete_pagination` | `test_shopify_adapter_phase1j2.py` | **PASSED** | Saves partial checkpoint cursor and resumes cleanly from exact `page_info` |
| **04** | `test_scenario_04_durable_webhook_inbox_deduplication` | `test_shopify_webhook_security_phase1j2.py` | **PASSED** | Duplicate webhook events rejected durably across worker restarts and new sessions |
| **05** | `test_scenario_05_shopify_signature_verification` | `test_shopify_webhook_security_phase1j2.py` | **PASSED** | Base64 HMAC-SHA256 signature verified; invalid signatures and tampered payloads fail-closed |
| **06** | `test_scenario_06_concurrent_duplicate_events` | `test_shopify_webhook_security_phase1j2.py` | **PASSED** | Multi-threaded concurrent webhook deliveries; row-level lock (`SELECT FOR UPDATE`) prevents double processing |
| **07** | `test_scenario_07_worker_restart_during_event_processing` | `test_shopify_webhook_security_phase1j2.py` | **PASSED** | Stale locks recovered after timeout without duplicate side effects |
| **08** | `test_scenario_08_refund_after_order_creation` | `test_shopify_adapter_phase1j2.py` | **PASSED** | Post-creation refund normalized and linked to parent order with negative adjustments |
| **09** | `test_scenario_09_order_cancellation` | `test_shopify_adapter_phase1j2.py` | **PASSED** | Cancelled orders normalized with cancellation reasons and zeroed net balances |
| **10** | `test_scenario_10_partial_refund` | `test_shopify_adapter_phase1j2.py` | **PASSED** | Partial refund records reflect reduced net balances and line-item specific credits |
| **11** | `test_scenario_11_delayed_fulfillment_event` | `test_shopify_adapter_phase1j2.py` | **PASSED** | Out-of-order fulfillment events matched to existing order records without state corruption |
| **12** | `test_scenario_12_rate_limiting_retry` | `test_shopify_adapter_phase1j2.py` | **PASSED** | Handles `X-Shopify-Shop-Api-Call-Limit` and HTTP 429 with backoff and retry |
| **13** | `test_scenario_13_api_timeout_and_recovery` | `test_shopify_adapter_phase1j2.py` | **PASSED** | Transient 504 Gateway Timeout handled cleanly; checkpoint saved as `INCOMPLETE` and resumed |
| **14** | `test_scenario_14_cross_tenant_event_access_prevention` | `test_shopify_webhook_security_phase1j2.py` | **PASSED** | Tenant isolation verified; Worker A cannot claim or view Tenant B inbox events |
| **15** | `test_scenario_15_stripe_payment_matched_to_shopify_order` | `test_cross_source_reconciliation_phase1j2.py` | **PASSED** | Shopify order reconciled with Stripe charge with confidence 1.0; classified as `MATCHED` |
| **16** | `test_scenario_16_unmatched_stripe_payment` | `test_cross_source_reconciliation_phase1j2.py` | **PASSED** | Orphan Stripe charge without Shopify order retained and reported as `UNMATCHED` |
| **17** | `test_scenario_17_shopify_order_without_stripe_payment` | `test_cross_source_reconciliation_phase1j2.py` | **PASSED** | Uncaptured Shopify order without Stripe payment retained and reported as `UNMATCHED` |
| **18** | `test_scenario_18_currency_mismatch_conflict` | `test_cross_source_reconciliation_phase1j2.py` | **PASSED** | Order in USD and charge in EUR flagged as `CONFLICT` with zero silent currency conversion |
| **19** | `test_scenario_19_partial_payment` | `test_cross_source_reconciliation_phase1j2.py` | **PASSED** | Order of \$100 with \$60 charge classified as `PARTIALLY_MATCHED` with \$40 outstanding balance |
| **20** | `test_scenario_20_synthetic_evidence_real_tenant_protection` | `test_cross_source_reconciliation_phase1j2.py` | **PASSED** | Synthetic/sandbox reconciliation for Apex strictly fails closed (`can_certify_source_completeness = False`) |

---

## 6. Full Platform Regression Census

A complete regression census across all 22 test suites was executed. All test suites passed with zero regressions:

```text
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-8.3.4, pluggy-1.5.0
collected 200 items

backend/tests/test_analytics_cadence_recalibration.py ...........          [  5%]
backend/tests/test_analytics_cadence_safety_gates.py ..........            [ 10%]
backend/tests/test_analytics_customer_readiness.py ............           [ 16%]
backend/tests/test_analytics_watermark.py ...........                     [ 22%]
backend/tests/test_connector_credential_security_phase1j2.py ...........   [ 27%]
backend/tests/test_cross_source_reconciliation_phase1j2.py .......        [ 31%]
backend/tests/test_data_gateway_customer_resolution.py ........           [ 35%]
backend/tests/test_manifest_api_auth_phase1i5.py ........                 [ 39%]
backend/tests/test_readiness_governance_phase1i3.py .......               [ 42%]
backend/tests/test_shopify_adapter_phase1j2.py .........                  [ 47%]
backend/tests/test_shopify_webhook_security_phase1j2.py ......             [ 50%]
backend/tests/test_signed_period_close_manifest.py ...........             [ 55%]
backend/tests/test_source_connector_phase1j1.py ...........               [ 61%]
backend/tests/test_source_sync_concurrency_phase1j1.py .......             [ 64%]
backend/tests/test_source_sync_persistence_phase1j1.py ........            [ 68%]
backend/tests/test_source_sync_recovery_phase1j1.py .........              [ 73%]
backend/tests/test_source_sync_security_phase1j1.py ..........             [ 78%]
backend/tests/test_staging_period_close_rehearsal_phase1i2.py .......      [ 81%]
backend/tests/test_stripe_adapter_phase1j2.py ...........                 [ 87%]
backend/tests/test_stripe_settlement_reconciliation_phase1j2.py .......   [ 90%]
backend/tests/test_stripe_webhook_security_phase1j2.py ......              [ 93%]
backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py ......        [ 96%]
backend/tests/test_watermark_remediation_phase1i4.py .......               [100%]

======================== 200 passed, 2 warnings in 6.49s =======================
```

**Key Census Highlights:**
- **Watermark & Manifest Certification Suites:** 100% pass rate.
- **Cadence Safety Gates & Ingestion:** 100% pass rate.
- **Durable Persistence & Concurrency:** 100% pass rate.
- **Credential Encryption & KMS:** 100% pass rate.
- **Stripe & Shopify Sandbox Adapters:** 100% pass rate.
- **Cross-Source Reconciliation:** 100% pass rate.

---

## 7. Staging Database Invariant Audit

Direct inspection of `nexus_staging_db` on PostgreSQL 16.15 (`127.0.0.1:5433`) confirmed that migration 021 applied cleanly and no production tenant invariants were compromised:

| Invariant Check | Target / Expected Value | Measured Staging Value | Status |
| :--- | :---: | :---: | :---: |
| **Alembic Database Revision** | `021_phase1j2_webhook_inbox` | `021_phase1j2_webhook_inbox` | **CONFIRMED** |
| **Apex Customers** | 1,000 | 1,000 | **CONFIRMED** |
| **Apex Sales Records** | 3,500 | 3,500 | **CONFIRMED** |
| **Apex Sale Items** | 11,221 | 11,221 | **CONFIRMED** |
| **Apex Active Watermarks** | 0 | 0 | **CONFIRMED** |
| **Apex Total Watermarks** | 0 | 0 | **CONFIRMED** |
| **Apex Webhook Inbox Rows** | 0 | 0 | **CONFIRMED** |
| **Apex Cadence Safety Status** | `diagnostic_only` | `diagnostic_only` | **CONFIRMED** |
| **Cadence Safety Reason** | `MISSING_WATERMARK` | `MISSING_WATERMARK` | **CONFIRMED** |

---

## 8. Governance Verdict & Next Steps

### 8.1 Formal Verdict: **GO**

Phase 1J.2.2 has achieved all architectural, security, and operational objectives:
1. **Durable Webhook Layer:** Webhook processing is now backed by PostgreSQL row-level locks and resilient to worker reboots, network retransmissions, and multi-tenant cross-talk.
2. **Shopify Sandbox Adapter:** Private app sandbox connectivity, RFC 5988 cursor pagination, rate limit throttling, and Base64 HMAC-SHA256 signature verification operate with zero regression.
3. **Cross-Source Reconciliation:** Multi-source reconciliation differentiates settlement evidence from commercial storefront evidence, flags uncaptured or orphan records, and protects against silent loss of data.
4. **Apex Tenant Quarantine:** Protected tenant isolation remained 100% unbreached across all migrations, operations, and test executions.

### 8.2 Recommended Next Phase

- **Phase 1J.3 — Multi-Source Period-Close Rehearsal & Authoritative Ingestion Pipeline:**
  - Connect the unified multi-source pipeline (Shopify commercial orders + Stripe payment settlements) into the period-close manifest generator.
  - Verify that dual-source manifests accurately reflect cross-source reconciliation status and require both commercial delivery and settlement confirmation before close.
  - Maintain the Apex Specialty Commerce quarantine until live source system credentials and migration procedures are formally authorized.

