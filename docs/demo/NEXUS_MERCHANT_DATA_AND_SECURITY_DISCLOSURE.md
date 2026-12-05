# NEXUS Merchant Data & Security Disclosure

**Platform:** NEXUS Unified Retail Intelligence  
**Document Classification:** Formal Security, Data Governance & Merchant Disclosure  
**Effective Date:** November 2026  
**Audience:** Prospective Retail Merchants, Legal Counsel, Chief Information Security Officers (CISOs), Data Protection Officers (DPOs)  

---

## 1. Status of Demonstration Data & Synthetic Independence

### 1.1 Synthetic Pilot Disclosure

All data, transactions, customer profiles, product catalogs, financial metrics, and communication histories presented during the **Harbor & Thread** demonstration are **100% synthetically generated and mathematically modeled**.

- **No Real-World PII:** No actual individuals, payment card details, phone numbers, physical addresses, or corporate email accounts are contained within the demonstration dataset.
- **Deterministic Generation:** The dataset was constructed using an isolated mathematical simulation engine initialized with random seed `4200`. The simulation models a fictional Dubai luxury apparel retailer operating two physical boutiques (The Dubai Mall and Mall of the Emirates) and an e-commerce storefront across 24 calendar months (November 2024 through October 2026).
- **Zero Third-Party Confidentiality Breach:** The demonstration environment contains zero proprietary data from any past, present, or prospective client of NEXUS.

---

## 2. Real-Merchant Onboarding Prerequisites & Mandatory Consent

### 2.1 The Two-Phase Onboarding Gate

NEXUS enforces an architectural and legal separation between demonstration environments and real-merchant production data. No real-world retail store data is ever ingested, parsed, or processed without passing through the formal **Two-Phase Onboarding Gate**:

```text
[Phase 1: Read-Only Preview]
         │
         ├── Read-only credentials provided
         ├── Schema compatibility verified (catalog, orders, customers)
         ├── Zero production analytics generated
         │
         ▼
[Mandatory Gate: Formal Written Consent]
         │
         ├── Signed Data Processing Agreement (DPA)
         ├── Explicit Merchant Owner Sign-Off
         ├── Designated Tenant Encryption Key Provisioned
         │
         ▼
[Phase 2: Production Ingestion]
         │
         ├── Read-only webhooks activated
         ├── Invariant-validated financial ledger created
         └── Human-In-The-Loop retention intelligence initiated
```

### 2.2 Instant Revocation Guarantee

The merchant retains sovereign control of access at all times:

- Revocation of the read-only OAuth token or API key in the merchant's e-commerce admin panel immediately terminates all ingestion pipelines.
- Upon merchant request, all historical customer records, analytical models, and audit logs are permanently purged from the tenant perimeter within 72 hours, with written certification provided.

---

## 3. Cryptographic Security & Secrets Architecture

### 3.1 Encryption at Rest & Envelope Encryption

- **API Credentials & Tokens:** All third-party credentials (e.g., Shopify API secrets, Stripe webhook signing keys) are encrypted using **AES-256-GCM envelope encryption**. Data encryption keys (DEKs) are dynamically generated per-tenant and wrapped by a master key (KEK) managed in an enterprise Key Management Service (AWS KMS or HashiCorp Vault).
- **Database & Storage:** Primary database storage (PostgreSQL) and cache storage (Redis) utilize full disk-level encryption (XTS-AES-256).

### 3.2 Encryption in Transit

- **TLS 1.3 Mandatory:** All communication between merchant systems, customer browsers, and the NEXUS platform is strictly enforced via Transport Layer Security (TLS 1.3), with legacy cipher suites rejected.
- **Mutual Authentication:** Microservice communications and database connection pools operate over encrypted SSL/TLS channels with strict certificate verification.

### 3.3 Cryptographic Webhook Authenticity

Every inbound webhook payload from merchant platforms must pass cryptographic signature verification before ingestion:

- Shopify: Validated via HMAC-SHA256 signature using the shared webhook secret.
- Stripe: Validated via cryptographic timestamp and signature header (`v1` signature scheme).
- Payloads with missing, expired, or invalid signatures are rejected at the edge with HTTP 401 Unauthorized and recorded in security monitoring logs.

---

## 4. Multi-Tenant Isolation & Zero-Leakage Invariants

### 4.1 Logical & Query-Level Isolation

- **Tenant-Scoped Foreign Keys:** Every database entity (customers, orders, line items, analytics runs, retention decisions) is strictly indexed with a non-null `tenant_id`.
- **Session-Level Tenant Context:** Backend ORM sessions enforce a mandatory tenant context filter on all database queries. Cross-tenant joins or queries lacking an explicit tenant context fail automatically at the application boundary.
- **Connection Isolation:** Database connection pooling isolates active queries, preventing transaction context leakage across worker threads.

### 4.2 Malformed Data Quarantine & Atomic Rollbacks

To prevent corrupt data or schema mutations from affecting operational stability:

- All order ingestion occurs within atomic database transactions.
- If a payload violates any core financial invariant (`line_total_sum != subtotal`, statutory tax calculation errors, unallocated discounts), the transaction performs an **atomic rollback**.
- The malformed payload is routed to an isolated **Dead-Letter Quarantine** table for inspection, ensuring that clean reporting data remains 100% uncorrupted.

---

## 5. Observability Privacy & PII Scrubbing

### 5.1 Sentry & Error Telemetry Configuration

To guarantee that sensitive customer and merchant financial data is never exposed to third-party error monitoring:

- Sentry error tracking is strictly configured with:

  ```python
  request_bodies = "never"
  send_default_pii = False
  ```

- No HTTP request bodies, customer personal information, payment details, or raw transaction payloads are ever captured or transmitted in error telemetry.

### 5.2 Automated Log Sanitization

All application logs pass through an automated regex sanitization filter prior to disk write or aggregation:

- Credit card / PAN sequences (Luhn-compliant numbers) -> `[REDACTED_PAN]`
- Email addresses -> `[REDACTED_EMAIL]`
- Authorization headers & API tokens -> `[REDACTED_TOKEN]`
- Customer phone numbers -> `[REDACTED_PHONE]`

---

## 6. Human-In-The-Loop (HITL) Governance & Auditability

### 6.1 Non-Autonomous Execution Guarantee

NEXUS is engineered as a **Decision Support System**, not an autonomous execution bot:

- **No Automated Outbound Communications:** NEXUS will never send emails, SMS messages, or promotional alerts to your customers without explicit human intervention.
- **No Automated Price Alterations:** NEXUS has zero write access to your store pricing or coupon databases. It cannot modify product prices or create unauthorized promotional codes.
- **Mandatory Review:** All retention recommendations must be explicitly reviewed, customized, and approved by an authorized merchant operator.

### 6.2 Immutable Append-Only Audit Ledger

Every human decision, recommendation approval, dismissal, and analyst execution is recorded in an immutable, append-only audit ledger:

- Recorded parameters include: UTC timestamp, authenticated user ID, client IP address, action code, recommendation ID, and a SHA-256 hash of the decision payload.
- Audit records cannot be updated or deleted by application users or administrators, providing an auditable trail for internal governance and financial reviews.

---

## 7. Data Ownership & Commercial Independence

### 7.1 Sole Merchant Ownership

The merchant retains **100% exclusive ownership, intellectual property rights, and commercial title** to all raw data, customer records, and transaction histories ingested by NEXUS.

- NEXUS claims zero ownership rights over merchant data.
- Merchant data is never monetized, brokered, pooled, or shared with other retailers or third parties.

### 7.2 Zero Model Training on Merchant Data

- Merchant data is **never used to train, fine-tune, or adjust public or multi-tenant machine learning models**.
- All predictive algorithms operate exclusively within the tenant boundary using localized statistical modeling and isolated analytical engines.

---

## 8. Compliance & Governance Summary Table

| Security & Governance Dimension | NEXUS Platform Specification |
| :--- | :--- |
| **Data Encryption at Rest** | AES-256-GCM with envelope key hierarchy |
| **Data Encryption in Transit** | Mandatory TLS 1.3 |
| **Third-Party API Access** | Strict Read-Only (`read_orders`, `read_products`, `read_customers`) |
| **Tenant Isolation Model** | Multi-tenant logical isolation with mandatory session-level filters |
| **Error Telemetry Privacy** | Sentry `request_bodies="never"`, zero PII transmission |
| **Write Access to Storefront** | **None** (Zero write permissions; zero automated discounting) |
| **Retention Action Execution** | Human-In-The-Loop (HITL) mandatory approval |
| **Audit Logging** | Cryptographically chained, append-only audit ledger |
| **Data Ownership** | 100% Merchant Owned; Zero public AI model training |
| **Demonstration Data Status** | 100% Synthetic & Deterministic (Harbor & Thread Pilot) |

---

## 9. Merchant Sign-Off & Acknowledgment

**Prospective Merchant Representative:**  
Name: ____________________________________________________  
Title: _____________________________________________________  
Organization: ______________________________________________  
Date: ______________________________________________________  

**NEXUS Platform Representative:**  
Name: ____________________________________________________  
Title: Lead Solutions Architect, NEXUS Platform  
Date: November 2026  
