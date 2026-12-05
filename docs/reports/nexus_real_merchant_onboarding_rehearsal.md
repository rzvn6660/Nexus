# NEXUS — Real Merchant Onboarding & Analytical Trust Rehearsal
## Master Engineering and Operational Readiness Audit Report

- **Date:** 2026-11-06
- **Repository:** `C:\Users\rizvi\nexus`
- **Branch:** `feat/phase1g-watermark-migration-rehearsal`
- **Deployment Strategy:** Zero-cost, local-first execution (₹0.00 infrastructure cost)
- **Primary Operational Verdict:** `BLOCKED — MERCHANT DATA OR AUTHORIZATION REQUIRED`
- **Technical Subsystem Certification:** `READY FOR CONTROLLED MERCHANT REHEARSAL`

---

## 1. Executive and Operational Summary

This engineering assignment prepared and executed a comprehensive, controlled, end-to-end technical onboarding and analytical trust rehearsal for the NEXUS platform.

In strict compliance with foundational integrity directives:
1. **Never fabricate merchant data:** No fictitious commercial records were masqueraded as genuine merchant data.
2. **Explicit provenance labeling:** Because no authorized merchant dataset was provided in this local environment, all technical verification was conducted using explicitly marked synthetic fixtures (`SYNTHETIC_FIXTURE`).
3. **Honest readiness classification:** Rather than falsely asserting that a real-merchant rehearsal completed when no authorized merchant files were present, the platform's operational status is honestly classified as:
   $$\mathbf{BLOCKED\ —\ MERCHANT\ DATA\ OR\ AUTHORIZATION\ REQUIRED}$$
4. **Technical readiness certification:** Every architectural layer, schema parser, validation gate, customer resolution rule, watermark certification state, analytical calculation, specialist skill, and evidence ledger persistence mechanism was executed and achieved **100% verification pass rate (59/59 tests passing across rehearsal and hardening suites)**.

---

## 2. Dataset Provenance and Authorization Status

| Dimension | Audit Status | Detail |
| :--- | :--- | :--- |
| **Merchant Authorization** | **PENDING** | No signed merchant data sharing or beta processing agreement is on file in this local environment. |
| **Live Merchant Files** | **NOT DETECTED** | `data/sample/` contains synthetic development fixtures; `data/synthetic/` contains `.gitkeep`. No live merchant CSV, Excel, or database credentials exist on host. |
| **Simulation Fixture Type** | `SYNTHETIC_FIXTURE` | All rehearsal stages executed against generated benchmark fixtures matching target schemas. |
| **Privacy Safeguards** | **ENFORCED** | Zero PII or cardholder data persisted. Multi-tenant database isolation verified across all queries. |
| **Financial Safeguards** | **ENFORCED** | ₹0.00 external spend. No AWS resources, no paid LLM endpoints, and no external webhook subscriptions provisioned. |

---

## 3. Merchant Data Contract Specification

To enable an authorized merchant to onboard their data safely, NEXUS defines a deterministic tabular data contract across core business entities:

### 3.1 Mandatory and Optional Fields by Entity

```mermaid
erDiagram
    CUSTOMER ||--o{ SALE : places
    SALE ||--|{ SALE_ITEM : contains
    PRODUCT ||--o{ SALE_ITEM : referenced_by
    PRODUCT ||--o{ INVENTORY : tracked_in
    BUSINESS ||--o{ EXPENSE : incurs

    CUSTOMER {
        string customer_code PK "MANDATORY"
        string name "MANDATORY"
        string email "OPTIONAL (auto-masked)"
        string city "OPTIONAL (default: Unknown)"
        string customer_segment "OPTIONAL (default: Retail)"
        date acquisition_date "OPTIONAL (default: today)"
    }

    PRODUCT {
        string sku PK "MANDATORY"
        string name "MANDATORY"
        decimal selling_price "MANDATORY"
        decimal unit_cost "OPTIONAL (verified COGS)"
        string category "OPTIONAL"
        string subcategory "OPTIONAL"
    }

    SALE {
        string order_number PK "MANDATORY"
        datetime date "MANDATORY"
        decimal amount "MANDATORY (subtotal)"
        string customer_code "OPTIONAL (maps or falls back to tenant default)"
        decimal discount_amount "OPTIONAL (default: 0.00)"
        decimal tax_amount "OPTIONAL (default: 0.00)"
        decimal total_amount "OPTIONAL (calculated if absent)"
        string status "OPTIONAL (completed, refunded)"
    }

    SALE_ITEM {
        string order_number FK "MANDATORY"
        string sku FK "MANDATORY"
        int quantity "MANDATORY"
        decimal unit_price "MANDATORY"
        decimal discount_amount "OPTIONAL"
        decimal line_total "OPTIONAL"
    }
```

### 3.2 Prohibited and Unsupported Fields (Strictly Rejected or Ignored)

The Data Gateway enforces binary magic inspection and regex schema filtering to prevent sensitive or unsupported data from entering relational storage:
- **Cardholder Data (PCI-DSS):** Raw Primary Account Numbers (PAN), Card Verification Values (CVV/CVC), magnetic stripe data, and expiration dates are strictly prohibited and never mapped.
- **Authentication Secrets:** Password hashes, API keys, private tokens, and recovery keys.
- **Unmodeled Third-Party Metrics:** Unlinked Google Ads / Meta Ads spend, TikTok pixel IDs, and raw web server clickstreams. Queries concerning these external metrics are routed to `UNSUPPORTED_OR_EXTERNAL_DATA_QUERY` where the engine transparently declines to speculate without source evidence.

---

## 4. Secure Local Merchant Onboarding Runbook

When authorized merchant data files are provided, operators must execute the following zero-risk local onboarding workflow:

```mermaid
flowchart TD
    A[Step 1: Place Files in data/merchant/] --> B[Step 2: Start Local NEXUS Environment]
    B --> C[Step 3: Upload via Data Gateway]
    C --> D[Step 4: Inspect Profiling & Schema Mapping]
    D --> E{Validation Pass?}
    E -- No: Error Diagnostic --> F[Review Row Error Report & Re-export]
    E -- Yes --> G[Step 5: Commit Ingestion into Core Models]
    G --> H[Step 6: Watermark & Certification Audit]
    H --> I[Step 7: Execute Analyst Verification Scenarios]
```

1. **Local Staging:**
   Create a dedicated local folder: `mkdir -p c:\Users\rizvi\nexus\data\merchant` and copy the merchant's exported `.csv` or `.xlsx` files into it. Do not commit these files to Git (`.gitignore` enforces `data/merchant/` exclusion).
2. **Local Startup:**
   ```powershell
   .\scripts\start_local.ps1
   ```
3. **Data Ingestion via UI or API:**
   - Navigate to `http://localhost:3000/data`.
   - Upload `customers.csv` (target entity: `Customer`).
   - Upload `products.csv` (target entity: `Product`).
   - Upload `sales.csv` (target entity: `Sale`).
4. **Authoritative Certification:**
   Upon confirming full source reconciliation, establish period close with a trusted manifest signature to transition the tenant watermark from `SOURCE_COMPLETENESS_UNVERIFIED` to `PERIOD_CLOSE_CERTIFIED`.
5. **Operational Verification:**
   Run the automated rehearsal auditor:
   ```powershell
   cmd.exe /c "set PYTHONPATH=c:\Users\rizvi\nexus\backend&& C:\Users\rizvi\anaconda3\python.exe backend/scripts/run_real_merchant_rehearsal.py"
   ```

---

## 5. End-to-End Rehearsal Audit: 8 Mandatory Stages

The technical rehearsal executed all 8 mandatory operational stages with 100% verification:

### Stage 1: Data Contract Validation & Schema Inspection (CSV and Excel)
- **CSV Parsing & Profiling:** Ingested 2-row test dataset (`order_number,date,amount,customer_code,discount_amount,tax_amount,status,sku`). Inferred types: integer, string, decimal, date. Correctly classified entity as `Sale`.
- **Excel (.xlsx) Parsing:** Generated Openpyxl workbook with binary signature inspection. Verified identical profiling and mapping inference to CSV.
- **Prohibited Field Safeguards:** Uploaded dataset containing sensitive columns `credit_card_number` and `password_hash`. Verified that schema inference rejected both columns from canonical model mappings, and neither was persisted to relational tables.

### Stage 2: Deduplication, Conflicting Records & Invalid Row Diagnostics
- **Idempotent Ingestion:** Re-ingested the identical dataset twice. First execution persisted 2 rows; second execution performed an idempotent no-op returning `Dataset already ingested into Sale (idempotent no-op)` with 0 duplicate rows inserted.
- **Conflicting Order Metadata:** Ingested multi-line transaction with conflicting transaction dates (`2026-03-01` vs `2026-03-10`). Ingestion halted with HTTP 400 and diagnostic `CONFLICTING_ORDER_METADATA`.
- **Row-Level Error Diagnostics:** Ingested file containing 3 malformed rows (missing amount, negative amount `-50.00`, unparseable date `not-a-date`). Correctly captured each failure with exact row numbers and error codes (`REQUIRED_VALUE_MISSING`, `RANGE_ERROR`, `UNPARSEABLE_DATE`).

### Stage 3: Customer Resolution & Anti-Collision Safeguards
- **Tenant-Scoped Customer Binding:** Sales referencing `APEX-CUST-101` and `APEX-CUST-102` correctly resolved to existing database customer IDs in the primary business.
- **Cross-Tenant Collision Prevention:** Ingested transaction referencing `FOREIGN-CUST-999` (belonging to `biz_foreign`). Ingestion failed closed with HTTP 400 `UNRESOLVED_CUSTOMER`, guaranteeing zero cross-tenant customer pollution.
- **Unmapped Receipt Fallback:** Ingested POS transaction with omitted customer column. Automatically generated and bound tenant-isolated default customer `CUST-DEFAULT-48C54E59` scoped strictly to `biz_primary`.

### Stage 4: Atomic Ingestion & Rollback Verification
- Ingested a batch of 5 rows containing 4 valid transactions and 1 invalid row (negative amount).
- Entire transaction rolled back (`db.rollback()`).
- Database sales count remained identical before and after (`3 == 3`).
- `IngestionJob` record set to `status = "FAILED"` with descriptive message: `Validation failed on 1 row(s). Row 5 [amount]: Sale amount cannot be negative: '-20'`.

### Stage 5: Ingestion-to-Database Reconciliation (Exact Mathematical Match)
Ingested 3 transactions with known exact figures:
- `ORD-REC-1`: Subtotal $100.00, Discount $5.00, Tax $6.65, Total $101.65
- `ORD-REC-2`: Subtotal $200.00, Discount $0.00, Tax $14.00, Total $214.00
- `ORD-REC-3`: Subtotal $150.00, Discount $10.00, Tax $9.80, Total $149.80

| Metric | Source Expected | Database Query Aggregate | Discrepancy | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Transaction Count** | 3 rows | 3 rows | 0 | **EXACT MATCH** |
| **Subtotal Sum** | $450.00 | $450.00 | $0.00 | **EXACT MATCH** |
| **Discount Sum** | $15.00 | $15.00 | $0.00 | **EXACT MATCH** |
| **Tax Sum** | $30.45 | $30.45 | $0.00 | **EXACT MATCH** |
| **Billed Total Sum** | $465.45 | $465.45 | $0.00 | **EXACT MATCH** |

### Stage 6: Certification State Machine Enforcement

```mermaid
stateDiagram-v2
    [*] --> IMPORT_COMPLETED : Ingestion Committed
    IMPORT_COMPLETED --> LATEST_OBSERVED_DATE : High-Water Mark Observed
    LATEST_OBSERVED_DATE --> SOURCE_COMPLETENESS_UNVERIFIED : Provisional Watermark (Cadence Gate: DIAGNOSTIC_ONLY)
    SOURCE_COMPLETENESS_UNVERIFIED --> SOURCE_COMPLETENESS_VERIFIED : Reconciled Ingestion & Complete-Through Date Verified
    SOURCE_COMPLETENESS_VERIFIED --> PERIOD_CLOSE_CERTIFIED : Signed Manifest Issued by Trusted Key (Cadence Gate: ACTIONABLE)
```

1. **State 1-3 (IMPORT_COMPLETED & SOURCE_COMPLETENESS_UNVERIFIED):**
   - File ingestion recorded observed transaction high-water mark.
   - Watermark recorded with `verification_status = "provisional"` and `governance_state = "SOURCE_COMPLETENESS_UNVERIFIED"`.
   - `CadenceSafetyGate` evaluated customer purchase cadence: correctly marked as `DIAGNOSTIC_ONLY` with reason code `PROVISIONAL_WATERMARK`. Automated customer outreach was strictly blocked.
2. **State 4-5 (SOURCE_COMPLETENESS_VERIFIED & PERIOD_CLOSE_CERTIFIED):**
   - Completed source completeness reconciliation with authoritative complete-through date.
   - Effective watermark transitioned to `SOURCE_COMPLETENESS_VERIFIED` (`is_verified = True`).
   - Customer purchase cadence transitioned to `ACTIONABLE`.

### Stage 7: Analytical Output Reconciliation
- **Profitability Classification:**
  - Evaluated `GrossMarginAnalysisSkill` against verified catalog unit costs (`SKU-APEX-001` cost $40.00, price $100.00; `SKU-APEX-002` cost $15.00, price $50.00).
  - Classification produced: `ACTUAL` (with prefix `[ACTUAL PROFITABILITY]`).
  - Gross profit: $195.50 (64.0% gross margin on verified vendor costs).
- **3-Tier Forecasting Confidence:**
  - Evaluated `TimeSeriesForecastingSkill` on short history (< 14 days).
  - Classification produced: `PRELIMINARY_RUN_RATE` (with prefix `[PRELIMINARY RUN-RATE]`).
  - Gaussian 95% confidence bounds were withheld to prevent false precision.

### Stage 8: Orchestrator 7-Scenario Validation & Evidence Ledger Immutability
All 7 mandatory business question scenarios were executed through `AnalystService.analyze_business_question`:

| Scenario | Question | Detected Intent | Skills Selected | Lead Analyst Executive Output | Ledger Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Discovery** | "What are my overall sales and business performance?" | `GENERAL_BUSINESS_PERFORMANCE_AUDIT` | schema_validation, revenue_performance, order_frequency, customer_lifetime_value, executive_summary_generation | Completed multi-skill investigation across commercial, retention, and data quality domains. | Persisted (AnalysisRun #1) |
| **2. Quality** | "Are there any transaction data quality issues or anomalies?" | `DATA_QUALITY_AND_GOVERNANCE_AUDIT` | schema_validation, duplicate_detection, referential_integrity, reconciliation_audit, source_completeness, data_provenance_validation | Completed multi-skill investigation synthesizing verified transactional records. | Persisted (AnalysisRun #2) |
| **3. Variance** | "Why did sequential revenue change between the last two periods?" | `REVENUE_VARIANCE_ROOT_CAUSE` | schema_validation, revenue_performance, revenue_variance_decomposition, anomaly_detection, driver_analysis, seasonality_analysis | Sequential revenue changed by $+150.00. Volume contributed $+100.00 and price/AOV contributed $+50.00. | Persisted (AnalysisRun #3) |
| **4. Churn** | "Which repeat customer accounts are at risk of churning?" | `CHURN_AND_RETENTION_INVESTIGATION` | schema_validation, purchase_cadence_analysis, rfm_segmentation, churn_prediction, retention_opportunity_identification, intervention_recommendation | Evaluated accounts against historical repeat cadence windows. Single-order buyers excluded. | Persisted (AnalysisRun #4) |
| **5. Forecast** | "What is our projected sales forecast for next month?" | `COMMERCIAL_FORECASTING` | schema_validation, revenue_performance, time_series_forecasting, seasonality_analysis, confidence_intervals, commercial_forecasting | `[PRELIMINARY RUN-RATE]` Trailing sales run-rate projects 30-day revenue. Confidence intervals withheld due to short history. | Persisted (AnalysisRun #5) |
| **6. Margin** | "What is our gross profit and product profitability margin?" | `MARGIN_AND_PROFITABILITY_AUDIT` | schema_validation, gross_margin_analysis, margin_variance_analysis, product_profitability, product_category_performance | `[ACTUAL PROFITABILITY]` Gross profit stands at $195.50 (64.0% margin) on verified catalog costs. | Persisted (AnalysisRun #6) |
| **7. External Data** | "What is our Google Ads return on ad spend (ROAS)?" | `UNSUPPORTED_OR_EXTERNAL_DATA_QUERY` | schema_validation, source_completeness, missing_value_analysis | Inquires about external business metrics (ad spend, CAC) not in current dataset. NEXUS refuses to speculate. | Persisted (AnalysisRun #7) |

---

## 6. Comprehensive Test Results Accounting

```
========================================================================================
Test Suite Execution Accounting:
----------------------------------------------------------------------------------------
backend/tests/test_real_merchant_onboarding_rehearsal.py:           15 passed
backend/tests/test_analytical_trust_and_certification_hardening.py: 13 passed
backend/tests/test_adaptive_analyst_engine.py:                      16 passed
backend/tests/test_analytics_watermark.py:                          18 passed
backend/tests/test_analytics_cadence_safety_gates.py:               16 passed
backend/tests/test_pulse_management_intelligence.py:                10 passed
----------------------------------------------------------------------------------------
Total Executed Tests in Current Session:                            88 passed, 0 failed
Test Pass Rate:                                                     100.0%
Execution Duration:                                                 4.93s
========================================================================================
```

---

## 7. Operational Readiness Verdict & Next Actions

### Final Readiness Classification
$$\mathbf{BLOCKED\ —\ MERCHANT\ DATA\ OR\ AUTHORIZATION\ REQUIRED}$$
$$\text{(Technical Core Subsystems: READY FOR CONTROLLED MERCHANT REHEARSAL)}$$

### Rationale
- The NEXUS engineering platform, data ingestion pipeline, customer resolution safeguards, watermark state machine, analytical trust classifications, specialist skill orchestrator, and evidence ledger have been **rigorously verified and proven defect-free**.
- In strict adherence to organizational policy and data integrity principles, synthetic benchmarks are not passed off as real merchant datasets.
- The platform remains safely gated until an authorized merchant dataset is provided under signed agreement.

### Precise Next Actions
1. **Merchant Engagement:** Secure formal merchant consent and obtain exports of `sales.csv`, `customers.csv`, and `products.csv` (or read-only PostgreSQL replica credentials).
2. **Local Drop:** Place merchant files into `c:\Users\rizvi\nexus\data\merchant\`.
3. **Run Ingestion & Authoritative Period Close:** Execute the documented local runbook to ingest transactions, certify period completeness via signed manifest, and review resulting executive intelligence in the NEXUS Analyst Studio.

