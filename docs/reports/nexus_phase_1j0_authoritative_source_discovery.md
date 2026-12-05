# NEXUS Phase 1J.0 — Authoritative Source Integration Discovery and Connector Selection

**Document ID:** `NEXUS-REPORT-1J0-DISCOVERY`  
**Date:** October 30, 2026  
**Status:** Completed  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Starting Commit:** `1898cd247de5ed8e4a2f00301a83d3eacc706a88`  
**Target Staging Database:** `nexus_staging_db` on PostgreSQL 16.15 (`127.0.0.1:5433`), Alembic revision `019_phase1i5_manifest_audit_hardening`  
**Target Tenant:** Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`)  

---

## 1. Executive Summary

Phase 1J.0 initiates the transition of NEXUS from synthetic rehearsal and hardening pipelines toward its first genuine, authoritative upstream source integration.

While Phase 1I.5 successfully proved the adversarial security, tenant isolation, and cryptographic integrity of the Signed Period-Close Manifest certification engine, **it did not establish that Apex Specialty Commerce's current imported dataset is complete, authenticated, or authoritative**.

This phase conducted an exhaustive baseline audit, investigated the provenance of Apex Specialty Commerce's source data, evaluated five leading commercial transaction platforms against strict completeness criteria, formulated the formal **Authoritative Source Completeness Contract**, and designed the modular **Source Connector Interface Architecture**.

### Key Outcomes
1. **Staging Invariants Verified:** Verified `nexus_staging_db` at revision `019_phase1i5_manifest_audit_hardening`. Apex invariants (1,000 customers, 3,500 sales, 11,221 sale items, 0 active watermarks, `DIAGNOSTIC_ONLY`, 0 sequence drift across 18 sequences) remain 100% intact.
2. **Provenance Reality Established:** Exhaustive code and database inspection confirmed that Apex's staging data originates entirely from synthetic CSV fixtures (`data/sample/sales.csv`) generated for Phase 3.3 acceptance tests. The NEXUS repository currently contains **zero metadata or configuration identifying Apex's actual real-world operational software**.
3. **Candidate Sources Evaluated:** Evaluated Shopify, Stripe, QuickBooks Online, Xero, and Square across 10 mission-critical dimensions. Stripe (score 55/60) and Shopify (score 52/60) emerged as the highest-scoring candidate architectures for settlement finality and line-item fidelity, respectively.
4. **Architectural Blueprints Delivered:**
   - Formal specification: [`docs/architecture/authoritative_source_completeness_contract.md`](file:///c:/Users/rizvi/nexus/docs/architecture/authoritative_source_completeness_contract.md)
   - Interface specification: [`docs/architecture/source_connector_interface.md`](file:///c:/Users/rizvi/nexus/docs/architecture/source_connector_interface.md)
   - Comparison matrix: [`scratch/phase1j0_connector_comparison.json`](file:///c:/Users/rizvi/nexus/scratch/phase1j0_connector_comparison.json)
5. **Phase 1J.1 Verdict:** **CONDITIONAL GO**. Architectural and synthetic testing frameworks are fully prepared, but connector implementation requires business-owner confirmation of Apex's production software stack.

---

## 2. Safe Baseline Audit and Invariant Verification

Before conducting discovery, the staging environment was subjected to an invariant audit:

```
Database: nexus_staging_db on 127.0.0.1:5433 (PostgreSQL 16.15)
Alembic Revision: 019_phase1i5_manifest_audit_hardening
Active Watermarks for Apex: 0
Apex Customers: 1,000
Apex Sales: 3,500
Apex Sale Items: 11,221
Sequence Drift: 0 across all 18 PostgreSQL sequences
Safety Gate Status: CadenceSafetyGate -> DIAGNOSTIC_ONLY
Test Baseline: 23/23 Phase 1I.5 adversarial security tests passing (0.61s)
```

No data modifications or watermark registrations occurred during this discovery phase.

---

## 3. Apex Specialty Commerce Source Data Reality

An exhaustive investigation was conducted to determine whether Apex's imported data could be tied to an upstream system of record:

### 3.1. Inspection of `data/sample/sales.csv` and Database Records
1. **Transaction Identifiers:** All transaction IDs follow the format `P33_050CF5_TXN-000001` through `P33_050CF5_TXN-003500`. Tracing this prefix through the codebase located its origin in `backend/tests/test_e2e_business_acceptance_phase33.py`, proving that the dataset was generated programmatically as an acceptance testing fixture.
2. **Missing Operational Metadata:** The CSV schema comprises generic fields (`id, transaction_number, customer_id, transaction_date, status, subtotal, discount_amount, tax_amount, total_amount, created_at, updated_at`). It lacks:
   - POS terminal or register identifiers.
   - Payment processor authorization codes or charge IDs (`ch_...`).
   - Payment method fingerprints (e.g. Visa 4242, cash, ACH).
   - Upstream order or invoice numbers.
3. **Database Records:** Inspection of the `uploaded_datasets` table in `nexus_staging_db` revealed that the dataset was registered as a manual file upload (`file_type = 'csv'`, `storage_path = 'data/sample/sales.csv'`).

### 3.2. Unresolved External Dependency
The NEXUS repository contains **no record, configuration file, or environment variable identifying the real-world operational software used by Apex Specialty Commerce**.

> [!CRITICAL]
> Inferring the upstream provider without merchant confirmation is strictly prohibited by NEXUS governance rules. The source software (Shopify, Stripe, Square, WooCommerce, QuickBooks, or custom POS) is an **unresolved external dependency** requiring formal business-owner confirmation.

---

## 4. Candidate Upstream Provider Evaluation

Five candidate transaction systems were evaluated against the Authoritative Source Completeness requirements. The full structured comparison is recorded in [`scratch/phase1j0_connector_comparison.json`](file:///c:/Users/rizvi/nexus/scratch/phase1j0_connector_comparison.json).

### 4.1. Evaluation Summary Table

| Evaluation Dimension | Stripe | Shopify (Admin API) | Square | QuickBooks Online | Xero |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Primary Archetype** | Payment Gateway | Retail / E-commerce | Hybrid Retail POS | General Ledger / ERP | Cloud Accounting |
| **Auth Mechanism** | Connect OAuth / RAK | OAuth 2.0 (Offline) | OAuth 2.0 | OAuth 2.0 (Rolling) | OAuth 2.0 (Rolling) |
| **Token Maintenance** | Low (Static RAK) | Low (Offline token) | Medium (30d refresh) | High (Single-use rotate) | High (Single-use rotate) |
| **Extraction Granularity** | Balance Transactions | Order & Line Items | Orders & Payments | Invoices & Receipts | Invoices & Receipts |
| **Pagination Scheme** | Cursor (`starting_after`)| Cursor (`pageInfo`) | Cursor (`cursor`) | Offset (`STARTPOSITION`)| Page number |
| **Settlement Evidence** | Payout (`po_...`) | Payout / Daily Close | Settlement Batch | `ClosingDate` Lock | `PeriodLockDate` Lock |
| **Webhook Security** | HMAC (`Stripe-Sig`) | HMAC (`X-Shopify-Hmac`)| HMAC (`x-square-sig`)| HMAC (`intuit-sig`) | HMAC (`x-xero-sig`) |
| **Rate Limit Model** | 100 req/sec | Cost / Leaky bucket | 10-20 req/sec | 500 req/min | 60 req/min (5k/day) |
| **Retroactive Edits** | Forward adjustments | New refund objects | Daily adjustment | Increments SyncToken | Rejects if locked |
| **Sandbox Fidelity** | Test Mode (Instant) | Partner Dev Store | Sandbox POS | Developer Sandbox | Demo Company |
| **Composite Score** | **55 / 60** | **52 / 60** | **52 / 60** | **45 / 60** | **42 / 60** |

### 4.2. Provider Strengths and Vulnerabilities

1. **Stripe (Score: 55/60):**
   - *Strengths:* Industry-standard settlement proof. A Stripe Payout (`po_...`) represents an irrevocable bank transfer. Webhook signatures (`t=..., v1=...`) have built-in replay protection. High rate limits (100 req/sec).
   - *Limitations:* Lacks item-level SKU details if the merchant processes charges as simple charge amounts rather than structured Checkout/Invoice sessions.
2. **Shopify (Score: 52/60):**
   - *Strengths:* Exceptional line-item granularity, customer linkage, and SKU tracking. Cursor-based GraphQL pagination is deterministic. Excellent sandbox fidelity via Partner Development Stores.
   - *Limitations:* Lacks an immutable accounting general-ledger period lock. Requires pairing with Shopify Payments Payouts for settlement proof.
3. **QuickBooks Online (Score: 45/60):**
   - *Strengths:* Provides a true accounting `ClosingDate` lock that prohibits historical modifications without password override.
   - *Limitations:* Complex, fragile OAuth token refresh cycle (single-use tokens that desynchronize under concurrent requests); offset pagination susceptible to phantom reads.
4. **Xero (Score: 42/60):**
   - *Strengths:* Strong `PeriodLockDate` lock.
   - *Limitations:* Extremely restrictive daily rate limit (5,000 requests/day per organization); complex token rotation.

---

## 5. Authoritative Source Completeness Contract

The formal contract is specified in [`docs/architecture/authoritative_source_completeness_contract.md`](file:///c:/Users/rizvi/nexus/docs/architecture/authoritative_source_completeness_contract.md). It establishes:

1. **Three-Tier Trust Boundary:** Uploader Assertions (Tier 1) can never establish completeness. Independent Authenticated Source Evidence (Tier 3) is strictly required.
2. **Source-Native Settlement Identifiers:** A period close must bind to a native upstream settlement artifact (e.g. Stripe Payout ID, Shopify Payout ID, QBO ClosingDate).
3. **Cursor Chain Hashes:** Pagination completeness is cryptographically guaranteed via a rolling SHA-256 hash chain of pagination cursors:
   $$H_k = \text{SHA-256}(H_{k-1} \,\|\, C_k)$$
4. **Mathematical Reconciliation Invariant:** Ingested totals must match source settlement totals with exact decimal precision:
   $$\left|\text{SourceNetSettled} - \text{IngestedNetSettled}\right| = \$0.00$$
5. **Fail-Closed Downstream Invariants:** Missing, contradictory, or unverified source evidence leaves the tenant in `DIAGNOSTIC_ONLY` status.

---

## 6. Source Connector Interface Architecture

The connector architecture is specified in [`docs/architecture/source_connector_interface.md`](file:///c:/Users/rizvi/nexus/docs/architecture/source_connector_interface.md). Core components include:

1. **`SourceConnectorAdapter` Abstract Base Class:** Standardizes `validate_credentials()`, `fetch_period_bounds()`, `stream_transactions()`, `fetch_settlement_evidence()`, and `verify_webhook_signature()`.
2. **`TenantConnectorCredential` Storage:** Secure database model storing credentials encrypted via AES-256-GCM envelope encryption using KMS keys. Zero plaintext secrets in database, logs, or traces.
3. **Inbound Webhook Ingress (`POST /api/v1/webhooks/{provider}/{business_id}`):** Constant-time HMAC signature verification, ±300s timestamp tolerance, and Redis/PostgreSQL idempotent event deduplication.
4. **Durable Background Sync Worker:** PostgreSQL advisory locking (`pg_try_advisory_xact_lock`), durable checkpoints in `connector_sync_checkpoints`, exponential backoff with full jitter on 429 backpressure, and dead-letter queues.

---

## 7. Sandbox Proof-of-Concept Design & 11 Test Scenarios

To prove the connector architecture prior to connecting any live merchant account, a synthetic sandbox proof-of-concept will be implemented in Phase 1J.1 across 11 test scenarios:

```mermaid
flowchart LR
    subgraph HappyPath["Happy Path Scenarios"]
        S1["1. Complete Sync &\nWatermark Promotion"]
        S2["2. Webhook Ingress &\nIdempotent Delivery"]
    end

    subgraph FailureModes["Adversarial & Fault Scenarios"]
        S3["3. Truncated Pagination Detection"]
        S4["4. Forged Webhook Signature Rejection"]
        S5["5. Out-of-Order Webhook Sequencing"]
        S6["6. Post-Close Retroactive Mutation"]
        S7["7. Expired Credential Refresh Failure"]
        S8["8. HTTP 429 Rate Limit Backoff"]
        S9["9. Network Outage Fail-Closed"]
        S10["10. Financial Reconciliation Mismatch"]
        S11["11. Cross-Tenant Credential Misuse"]
    end
```

### The 11 Test Scenarios
1. **Complete Sync & Promotion:** Full extraction of a closed period with valid cursor chain, zero-delta reconciliation, and successful watermark promotion.
2. **Truncated Pagination Detection:** Worker artificially halts pagination mid-stream; system detects broken cursor chain hash and refuses certification.
3. **Duplicate Webhook Delivery:** Replaying identical webhook payloads yields HTTP 200 with zero duplicate ingestion.
4. **Forged Webhook Signature:** Payload with invalid HMAC signature is rejected with HTTP 401 Unauthorized.
5. **Out-of-Order Webhook Delivery:** Events arriving out of chronological order are sequenced correctly by transaction timestamp.
6. **Post-Close Retroactive Adjustment:** Simulated refund in a closed period triggers forward adjustment in the next period without invalidating historical watermark.
7. **Credential Expiration & Refresh:** Automated OAuth token refresh loop successfully exchanges expired access token; failure halts sync safely.
8. **Rate Limiting & Backpressure:** Upstream returns HTTP 429 with `Retry-After`; worker enters exponential backoff and completes sync after replenishment.
9. **Upstream Outage & Timeout:** Simulated network failure halts extraction gracefully without committing partial state.
10. **Financial Reconciliation Discrepancy:** Fabricated $0.01 mismatch between transaction sum and settlement payout triggers immediate certification failure.
11. **Cross-Tenant Credential Isolation:** Attempting to query Tenant A's account with Tenant B's credentials triggers immediate tenant boundary rejection.

---

## 8. Primary Provider Recommendation

### Dual Recommendation: Shopify + Stripe
Based on architectural evaluation:
1. **If Apex operates Retail / E-commerce:** **Shopify** (Admin API) is the primary recommendation. It delivers superior customer, line-item, and SKU data required for customer cadence modeling. When paired with **Shopify Payments** (backed by Stripe), it provides irrevocable Payout settlement artifacts.
2. **If Apex operates B2B Wholesale / Invoicing:** **QuickBooks Online** is recommended for its native `ClosingDate` accounting lock.

---

## 9. Merchant Onboarding Discovery Questionnaire

Because the real-world operational software for Apex Specialty Commerce is unconfirmed in the repository, the following questionnaire must be submitted to the Apex business owner:

```markdown
### NEXUS Authoritative Source Onboarding Questionnaire: Apex Specialty Commerce

1. Primary System of Record:
   - What software do you use to record daily customer sales? (e.g., Shopify, Square, WooCommerce, QuickBooks Online, NetSuite, Lightspeed, Custom POS)?
2. Payment Processing & Banking Settlement:
   - What payment processor settles funds to your commercial bank account? (e.g., Stripe, Shopify Payments, Square, Authorize.net)?
   - Do you receive daily batched payouts?
3. Period Closure Practices:
   - How do you "close the books" at the end of each month? Do you lock accounting dates in QuickBooks/Xero, or reconcile against bank settlement deposits?
4. API & Integration Access:
   - Can an administrative user provide API credentials (OAuth authorization or Restricted API Key) with read-only access to orders and payouts?
```

---

## 10. Phase 1J.1 Recommendation & Decision Gate

### Verdict: CONDITIONAL GO

#### Conditions for Proceeding to Phase 1J.1:
1. **Merchant Confirmation:** The Apex Specialty Commerce business owner must complete the discovery questionnaire confirming their upstream system.
2. **Sandbox-Only Prototyping:** Phase 1J.1 must implement the `SourceConnectorAdapter` using synthetic sandbox environments (e.g. Shopify Partner Dev Store or Stripe Test Mode) before connecting live accounts.
3. **Zero Mutation Invariant:** No watermark registration, data modification, or pilot authorization may occur for Apex Specialty Commerce until the 11 sandbox test scenarios pass completely.

---

*(End of Report)*

