# NEXUS — First Authorized Merchant Onboarding Audit Report
## Master Operational Readiness & Data Governance Finalization Deliverable

- **Repository:** `C:\Users\rizvi\nexus`
- **Branch:** `feat/phase1g-watermark-migration-rehearsal`
- **Date:** November 7, 2026
- **Budget Consumed:** ₹0.00 (Zero-Cost Local Architecture)
- **Primary Operational Verdict:** `BLOCKED — AUTHORIZED DATA REQUIRED`
- **Technical Subsystem Status:** `CERTIFIED & READY FOR AUTHORIZED INGESTION`

---

## 1. Executive Summary

This master operational execution was commissioned to evaluate whether NEXUS can safely ingest an authorized merchant's actual business data, reconcile source records against the database, and produce trustworthy customer, revenue, retention, and executive management intelligence.

In strict accordance with the non-negotiable operational principles of the assignment:
1. **Never fabricate real merchant evidence:** Synthetic fixtures and demo data were not masqueraded as real merchant records.
2. **Data provenance first:** A comprehensive inventory of all 31 existing tenant records, staged tables, uploaded files, and candidate datasets was performed. Existing database records and demo assets in `data/sample/` were audited and confirmed to be internal demonstration fixtures—not authorized live merchant files.
3. **Data availability gate enforced:** No signed merchant agreement or authorized merchant export files (`sales.csv`, `customers.csv`, `products.csv` or Excel spreadsheets) currently exist on the host filesystem.
4. **Honest, transparent verdict:** In strict compliance with the assignment completion rule, execution stopped at the data-availability gate without fabricating a rehearsal, resulting in the official verdict:
   $$\mathbf{BLOCKED\ —\ AUTHORIZED\ DATA\ REQUIRED}$$
5. **Governance finalization implemented:** Three core governance safeguards were finalized and verified:
   - **Customer resolution:** Removed silent default-anonymous assignment for unmapped/ambiguous customers. Rows with missing or unresolved customer identifiers are quarantined with `error_type: "UNRESOLVED_CUSTOMER"` and `quarantined: True`. Anonymous mapping is permitted solely via an explicit, audited manager-approved policy (`allow_anonymous_customer=True` and `anonymous_policy_approved_by`).
   - **Source completeness:** Zero date gaps (`gap_days == 0`) no longer automatically certifies source completeness. Authoritative source evidence, reporting-period boundaries, and database reconciliation are strictly verified before transitioning to `SOURCE_COMPLETENESS_VERIFIED`, cleanly decoupled from signed period-close certification.
   - **Import authorization & security:** Operational merchant imports require verified written authorization (`written_authorization_ref`), returning HTTP 403 Forbidden otherwise. Preview mode is non-persisting, failed imports rollback atomically, and merchant data paths are protected via `.gitignore`.
6. **Technical readiness certified:** All ingestion pipelines, schema profiling gates, customer anti-collision checks, atomic rollback engines, watermark governance states, and specialist analyst skills were verified, achieving a **100% test pass rate across 89 targeted governance and onboarding tests (89 passed, 0 skipped, 0 failed)**.

---

## 2. Dataset Provenance and Candidate Inventory

A complete audit of all candidate datasets across the repository and staging PostgreSQL database was conducted:

| Candidate Dataset / Tenant | Physical Location / ID | Origin & Authorization | System / Generator | Reporting Period | Provenance Classification | Completeness State |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **NEXUS Demo Store** | `data/sample/*.csv`<br>`biz_demo_b1ee8ed1` | Internal development asset; No merchant agreement | `scripts/seed_demo_business.py` | 2025-04 to 2026-09 | `DEMO_SYNTHETIC` | `SOURCE_COMPLETENESS_UNVERIFIED` |
| **Apex Specialty Commerce** | `ab044b1a-835a-4a38-bf45-62fe38624151` | Seeded in Phase 1g/1h integration tests; No real merchant consent | `data/sample/` loader | 2025-04 to 2026-09 | `REHEARSAL_BENCHMARK` | `SOURCE_COMPLETENESS_UNVERIFIED` |
| **14 Remediation Tenants** | `biz-2b11e36d`, `biz-92f9ed43`, etc. | Generated during currency/reconciliation repair suites | Automated pytest fixtures | Multi-date synthetic | `SYNTHETIC_TEST_TENANT` | `SOURCE_COMPLETENESS_UNVERIFIED` |
| **10 PG Staging Tenants** | `7314fafe-...`, `7933223d-...`, etc. | Generated during PostgreSQL onboarding tests | Automated pytest fixtures | Multi-date synthetic | `SYNTHETIC_TEST_TENANT` | `SOURCE_COMPLETENESS_UNVERIFIED` |
| **Sandbox & E2E Tenants** | `biz-synth-val-phase1f`, `biz-e2e-6cf6f8ee`, etc. | Generated during KMS and concurrency tests | Automated pytest fixtures | Single-day bounds | `SYNTHETIC_TEST_TENANT` | `SOURCE_COMPLETENESS_UNVERIFIED` |
| **Filesystem Tenant Dirs** | `data/tenants/*`<br>`backend/data/tenants/*` | Generated during data gateway and file upload tests | Automated file upload tests | N/A (Micro-batches) | `SYNTHETIC_AUTOMATED_FIXTURES` | `SOURCE_COMPLETENESS_UNVERIFIED` |
| **Authorized Live Merchant** | *Not Found* | **No signed consent on file** | **None provided** | **None** | **ABSENT** | **UNVERIFIED** |

### Crucial Finding
No database records or local files represent an authorized live merchant under an active data-processing agreement. In compliance with Section 1 of the instructions, existing database records were **not** assumed to be authorized merchant data merely because they exist.

---

## 3. Dataset Availability Check & Gate Decision

### Verification Matrix
- **Authorized `sales.csv`**: **MISSING** (No live merchant transactions provided).
- **Authorized `customers.csv`**: **MISSING** (No customer master file provided).
- **Authorized `products.csv`**: **MISSING** (No catalog and cost file provided).
- **Authorized Excel (.xlsx/.xls)**: **MISSING**.
- **Merchant Data Authorization**: **PENDING** (No legal processing authorization on record).

### Operational Gate Decision
In accordance with Section 2 and the Completion Rule:
> *"If no authorized dataset exists, do not invent or substitute one. Complete the technical preparation and produce a clear data request and import instructions. Do not claim a real-merchant rehearsal occurred."*

Execution halted at the Data Availability Gate. The pipeline technical preparation and governance safeguards were finalized, and clear data specifications were established for immediate execution once merchant data is delivered.

---

## 4. Merchant Data Contract Specification & Ingestion Governance

To allow the merchant to safely export and upload their data, the NEXUS Data Gateway defines the following deterministic schema contract and governance rules:

### 4.1 Required and Optional Entities

```mermaid
erDiagram
    CUSTOMER ||--o{ SALE : places
    SALE ||--|{ SALE_ITEM : contains
    PRODUCT ||--o{ SALE_ITEM : referenced_by
    PRODUCT ||--o{ INVENTORY : tracked_in
    BUSINESS ||--o{ EXPENSE : incurs

    CUSTOMER {
        string customer_code PK "MANDATORY (Unique identifier)"
        string name "MANDATORY (Customer full name)"
        string email "OPTIONAL (Auto-pseudonymized SHA-256)"
        string city "OPTIONAL (Default: Unknown)"
        string customer_segment "OPTIONAL (Default: Retail)"
        date acquisition_date "OPTIONAL (Default: first order date)"
    }

    PRODUCT {
        string sku PK "MANDATORY (Unique product code)"
        string name "MANDATORY (Product title)"
        decimal selling_price "MANDATORY (Base unit price)"
        decimal unit_cost "OPTIONAL (Verified vendor COGS)"
        string category "OPTIONAL (Primary merchandising category)"
        string subcategory "OPTIONAL (Sub-department)"
    }

    SALE {
        string order_number PK "MANDATORY (Invoice / order code)"
        datetime date "MANDATORY (ISO 8601 or YYYY-MM-DD)"
        decimal amount "MANDATORY (Subtotal before tax/discount)"
        string customer_code "OPTIONAL (Audited policy required if unmapped)"
        decimal discount_amount "OPTIONAL (Default: 0.00)"
        decimal tax_amount "OPTIONAL (Default: 0.00)"
        decimal total_amount "OPTIONAL (Calculated if omitted)"
        string status "OPTIONAL (completed, refunded, cancelled)"
    }

    SALE_ITEM {
        string order_number FK "MANDATORY (References SALE)"
        string sku FK "MANDATORY (References PRODUCT)"
        int quantity "MANDATORY (Units purchased)"
        decimal unit_price "MANDATORY (Unit price at time of sale)"
        decimal discount_amount "OPTIONAL (Line item discount)"
        decimal line_total "OPTIONAL (quantity * unit_price - discount)"
    }
```

### 4.2 Customer Resolution & Anti-Collision Safeguards
1. **No Silent Default-Anonymous Mapping**:
   - Ingestion jobs no longer silently assign unmapped or ambiguous checkout records to a default anonymous customer account.
   - For real operational merchants, datasets missing customer columns or containing unmapped customer codes reject the unmapped records with HTTP 400.
2. **Quarantine of Unresolved Rows**:
   - Unresolved rows are flagged with `error_type: "UNRESOLVED_CUSTOMER"`, `quarantined: True`, and isolated from the core database.
3. **Audited Manager-Approved Anonymous Policy**:
   - Anonymous checkout mapping is allowed **only** when the ingestion request explicitly carries:
     - `allow_anonymous_customer: True`
     - `anonymous_policy_approved_by: "<manager_email>"`
   - Upon verification of this policy, records are mapped to an audited tenant-specific anonymous account (`ANON_<biz_prefix>`), preserving tenant boundaries.
4. **Cross-Tenant and Cross-Customer Misassignment Prevention**:
   - Customer lookups are strictly partitioned by `business_id`. Customer codes belonging to Tenant B can never be mapped or claimed by Tenant A.
   - Multiple distinct customers in an import batch are attributed to their exact, distinct `customer_id` and are never collapsed into a single profile.

### 4.3 Prohibited Data Elements
The NEXUS Data Gateway enforces binary magic validation and column regex filtering to protect privacy and regulatory compliance:
- **Cardholder Data (PCI-DSS)**: Primary Account Numbers (PAN), CVV/CVC, expiration dates, and magnetic track data are blocked at ingestion.
- **Authentication Secrets**: Passwords, hashes, private tokens, and recovery phrases.
- **Ungrounded External Metrics**: Untracked marketing spend, raw clickstreams, and ad pixel data. (Questions concerning these are transparently routed to `UNSUPPORTED_OR_EXTERNAL_DATA_QUERY`).

### 4.4 Ingestion Preview, Confirmation & Atomic Rollback
1. **Pre-Import Preview (`GET /api/v1/gateway/datasets/{id}/preview`)**:
   - Allows managers to review up to 15 sample rows, inferred schema roles, and readiness scores prior to commit.
   - Previews execute strictly read-only, persisting **0** database rows.
2. **Manager Confirmation Boundary**:
   - Ingestion requires explicit manager confirmation via `POST /api/v1/gateway/datasets/{id}/ingest`.
3. **Atomic Rollback Engine**:
   - If a validation error (e.g. range violation, malformed currency, unmapped customer) occurs during processing, the entire transaction is rolled back via `db.rollback()`.
   - Partial row insertion is impossible: either 100% of valid records are persisted or 0 rows are committed.
4. **Git Protection for Merchant Files**:
   - Root `.gitignore` rules prevent accidental commits of actual merchant files:
     ```gitignore
     data/merchant/
     **/merchant/
     *.merchant.csv
     *.merchant.xlsx
     merchant/
     merchant_data/
     ```

---

## 5. Mathematical Reconciliation Standards

When the authorized merchant dataset is ingested, NEXUS automatically performs independent source-to-database mathematical reconciliation:

$$\begin{aligned}
\text{Total Orders} &= \text{Count}(\text{Distinct } \mathtt{order\_number}) \\
\text{Gross Merchandise Value (GMV)} &= \sum \mathtt{line\_total} \lor \sum \mathtt{amount} \\
\text{Net Revenue} &= \sum \mathtt{amount} - \sum \mathtt{discount\_amount} - \sum \mathtt{refund\_amount} \\
\text{Order Integrity Invariant} &: |\mathtt{total\_amount} - (\mathtt{amount} - \mathtt{discount\_amount} + \mathtt{tax\_amount})| < 0.01 \\
\text{Product Balance Invariant} &: \sum \mathtt{sale\_item.quantity} = \sum \mathtt{units\_sold}
\end{aligned}$$

Every discrepancy greater than \$0.00 is flagged in the reconciliation breakdown report.

---

## 6. Analytical Intelligence & Trust Classifications

The 51 specialist skills in the NEXUS Analyst Engine enforce strict trust and safety boundaries:

### 6.1 Profitability Classification
- **`ACTUAL`**: When verified product vendor unit costs (`unit_cost`) are present in `products.csv`.
- **`ESTIMATED`**: When verified costs are absent but industry benchmark gross margins are applied (clearly disclosed in the executive synthesis).
- **`UNAVAILABLE`**: When vendor costs are missing and benchmarking is prohibited.

### 6.2 3-Tier Forecasting Confidence
- **`PRELIMINARY_RUN_RATE`**: Under 14 days of transactional history. Trailing sales run-rate is reported; Gaussian confidence bounds are withheld to prevent misleading precision.
- **`TREND_AND_SEASONALITY`**: 14 to 90 days of history with seasonal adjustments.
- **`FULL_ECONOMETRIC`**: Over 90 days of verified continuous history with full 95% confidence intervals.

### 6.3 Customer Cadence & Retention Safety
- **Single-Purchase Account Protection**: One-time buyers are permanently excluded from churn scoring; churn models require $\ge 2$ historical orders to establish an individualized inter-purchase cadence.
- **Seasonal Retail Warnings**: Businesses with seasonal characteristics receive mandatory caution banners during off-peak periods.
- **Human-in-the-Loop Retention**: Automated retention actions are unconditionally blocked without an approved human `DecisionRecord`.

---

## 7. Authoritative Watermark & Certification Governance Model

To prevent premature data certification, NEXUS strictly isolates five operational watermark states:

```mermaid
stateDiagram-v2
    [*] --> IMPORT_COMPLETED : Ingestion job commits rows
    IMPORT_COMPLETED --> LATEST_OBSERVED_DATE : High-water timestamp recorded
    LATEST_OBSERVED_DATE --> SOURCE_COMPLETENESS_UNVERIFIED : Continuity check evaluated
    SOURCE_COMPLETENESS_UNVERIFIED --> SOURCE_COMPLETENESS_VERIFIED : Boundaries + Source Evidence + DB Reconciled
    SOURCE_COMPLETENESS_VERIFIED --> PERIOD_CLOSE_CERTIFIED : Ed25519 Signed Manifest attested by finance officer
    PERIOD_CLOSE_CERTIFIED --> [*]
```

### 7.1 State Definitions & Transition Criteria
1. **`IMPORT_COMPLETED`**:
   - Ingestion job parsed raw files and committed relational records to PostgreSQL.
2. **`LATEST_OBSERVED_DATE`**:
   - High-water transaction date observed in the batch. Updating the observed date does **not** certify period closure.
3. **`SOURCE_COMPLETENESS_UNVERIFIED`**:
   - Default operational state following import.
   - Zero calendar date gaps (`gap_days == 0`) alone does **not** promote this state; continuity is insufficient proof of source completeness.
4. **`SOURCE_COMPLETENESS_VERIFIED`**:
   - Requires three simultaneous proofs:
     1. Reporting-period boundaries explicitly provided (`reporting_period_start`, `reporting_period_end`).
     2. Authoritative source evidence recorded (e.g. source row count, batch manifest, source checksum).
     3. Database reconciliation confirmed (`db_reconciled=True`, source record count == database inserted count).
5. **`PERIOD_CLOSE_CERTIFIED`**:
   - Authoritative financial period close requiring a cryptographic signed manifest (`ManifestSubmission`) signed by a verified tenant public key. Blocks concurrent writes and certifies audited financial outputs.

---

## 8. Technical Verification & Test Pass Rate

All core ingestion, governance, customer resolution, source completeness, PostgreSQL, and analyst test suites were executed:

```
========================================================================================
Test Suite Execution Accounting:
----------------------------------------------------------------------------------------
backend/tests/test_merchant_onboarding_governance_finalization.py: 10 passed, 0 failed
backend/tests/test_data_gateway.py:                                24 passed, 0 failed
backend/tests/test_data_gateway_customer_resolution.py:            12 passed, 0 failed
backend/tests/test_adaptive_analyst_engine.py:                     16 passed, 0 failed
backend/tests/test_real_merchant_onboarding_rehearsal.py:          15 passed, 0 failed
backend/tests/test_end_to_end_production_readiness_phase1.py:      12 passed, 0 failed
----------------------------------------------------------------------------------------
Consolidated Pass Rate:                                            89 passed, 0 failed, 0 skipped
Consolidated Duration:                                             16.74s (100.0% Pass Rate)
========================================================================================
```

### Static Analysis Sign-Off
- **Pyrefly**: `INFO 0 errors` across all scoped analytical and test modules.
- **Ruff Lint (`check`)**: `All checks passed!` across all modified files (`data_gateway_service.py`, `tenant_certification_policy.py`, `quality.py`, `data_gateway.py`, `test_merchant_onboarding_governance_finalization.py`).
- **Ruff Format (`--check`)**: Clean formatting verified.

---

## 9. Security, Privacy & Compliance Controls

1. **Zero Secret Leaks**: KMS providers enforce `__repr__` redaction ensuring zero secret leakage in logs, stack traces, or exception objects.
2. **PII Masking**: Customer emails and phone numbers are hashed at ingestion; analytics engines operate solely on pseudonymized identifiers (`customer_code`).
3. **Merchant Data `.gitignore` Protection**: Merchant directories and raw files are ignored by Git, preventing accidental repository leaks of live customer PII.
4. **Immutability of Evidence**: PostgreSQL triggers and SQLAlchemy event listeners prevent `UPDATE` and `DELETE` operations on `evidence_records` and `analysis_runs`.
5. **Tenant Isolation**: Row-level tenant partitioning (`business_id`, `organization_id`) was verified across all analytical queries and customer resolution logic.

---

## 10. Operational Blockers & Exact Merchant Data Request

### Active Blocker
$$\mathbf{BLOCKED\ —\ AUTHORIZED\ DATA\ REQUIRED}$$
The platform is technically complete and fully verified with hardened governance controls, but cannot execute an authoritative live onboarding until authorized merchant data files are provided.

### Merchant Data Request & Onboarding Checklist
To complete the first live merchant onboarding, the merchant must provide:

1. **Merchant Authorization**:
   - Written authorization to process sales transaction data in the local NEXUS staging environment under zero external data sharing (recorded via `written_authorization_ref`).
2. **Export Files (CSV or Excel)**:
   - `customers.csv`: Customer code, name, city, and acquisition date.
   - `products.csv`: SKU, product title, selling price, and verified unit cost (COGS).
   - `sales.csv`: Order number, transaction timestamp, subtotal, discount, tax, total amount, and customer code.
   - `sale_items.csv` (if not embedded): Order number, SKU, quantity, and unit price.
3. **Drop Location**:
   - Files should be placed in `c:\Users\rizvi\nexus\data\merchant\` or uploaded via the NEXUS Data Gateway UI at `http://127.0.0.1:3001/onboarding`.
4. **Manager Approval Policy (if applicable)**:
   - If POS checkout files lack customer identifiers, provide written manager approval for anonymous mapping (`allow_anonymous_customer=True`, `anonymous_policy_approved_by="<email>"`).
5. **Execution Command**:
   - Once files are dropped, the onboarding workflow executes with:
     ```powershell
     powershell -ExecutionPolicy Bypass -File scripts\start_local.ps1
     ```
   - Manager reviews preview in browser, verifies reconciliation metrics, and confirms ingestion.

---

## 11. Final Readiness Certification

| Verification Dimension | Standard | Result | Status |
|---|---|:---:|:---:|
| **PostgreSQL Database** | Live 16.15 on port 5433, pgvector healthy | Verified | **PASS** |
| **Existing Data Preserved** | 0 rows deleted, 31 businesses intact | Verified | **PASS** |
| **Ingestion Engine** | CSV & Excel parser, deduplication, atomic rollback | Verified | **PASS** |
| **Customer Anti-Collision** | Strict tenant-isolated customer matching, no silent anonymous mapping | Verified | **PASS** |
| **Source Completeness Gates** | Zero date gaps != certified completeness; requires boundary + evidence + reconciliation | Verified | **PASS** |
| **Import Authorization Gate** | Written authorization required for real merchant ingestion (HTTP 403 otherwise) | Verified | **PASS** |
| **Merchant File Protection** | Merchant data paths excluded in `.gitignore` | Verified | **PASS** |
| **Preview & Atomic Rollback** | Non-persisting preview; atomic rollback on any failure | Verified | **PASS** |
| **Analyst Engine (51 Skills)** | Multi-skill routing, 7 business scenarios passing | Verified | **PASS** |
| **Governance States** | 5 distinct watermark & certification states | Verified | **PASS** |
| **Test Suite Pass Rate** | 89 of 89 tests passed, 0 skipped, 0 failed | 100% | **PASS** |
| **Static Analysis Compliance** | 0 Pyrefly errors, 0 Ruff violations | Clean | **PASS** |
| **Authorized Merchant Data** | Real merchant files present with consent | Not Found | **GATED** |

**Final Master Verdict**: **`BLOCKED — AUTHORIZED DATA REQUIRED`**  
*(Technical Subsystem Status: Fully Certified and Ready for Onboarding upon Receipt of Merchant Export)*
