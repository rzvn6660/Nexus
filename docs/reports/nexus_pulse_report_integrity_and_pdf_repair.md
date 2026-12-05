# NEXUS — Pulse Report Integrity, PDF Download & Idempotency Hardening
**Operational Recovery & Verification Report**
**Environment:** Local Staging (Zero-Cost, Local-First Architecture)
**Repository:** `C:\Users\rizvi\nexus`
**Date:** November 8, 2026
**Status:** COMPLETE & VERIFIED

---

## 1. Executive Summary & Recovery Context

### 1.1 Recovery from Interrupted Session
The previous engineering task (*Pulse Report Integrity & PDF Download Repair*) terminated prematurely due to an agent runtime timeout. The repository was safely inspected and recovered without discarding or overwriting valid modifications.

### 1.2 Inspection of Modified Files (+137 insertions, 0 deletions)
A forensic Git analysis identified the three files modified prior to interruption:
1. `backend/app/analytics/customer/readiness.py` (+2 lines): Adds safety caution notice when tenant ingestion watermarks are stale or missing.
2. `backend/app/api/v1/api.py` (+6 lines): Mounts sub-routers for connectors, analyst studio, and pulse management reporting under `/api/v1/`.
3. `frontend/src/services/analytics.ts` (+129 lines): Implements Human-in-the-Loop (HITL) manager override endpoints and cadence governance RPC methods.

All three modifications were confirmed valid, fully aligned with system integrity, and preserved intact with zero deletions.

---

## 2. Section A — PDF Download Authorization & HTTP 401 Repair

### 2.1 Root Cause of HTTP 401 Unauthorized
When users clicked the **Download PDF** action in the Reports archive or Preview drawer, the request failed with `HTTP 401 Unauthorized`.

- **Root Cause Identified:** In `frontend/src/services/pulse.ts` (line 97), the download routine retrieved the session authentication token using `localStorage.getItem('nexus_token')`. However, the authentication service (`frontend/src/services/auth.ts`) stores the active JWT under the key `nexus_access_token` and exposes the getter `AuthService.getToken()`.
- **Failure Chain:** The PDF download request omitted the `Authorization: Bearer <token>` header. The FastAPI backend dependency `get_analytics_business_id` called `verify_user_business_access`, which raised `HTTPException(401, detail="Authentication credentials required to access this business workspace.")`.

### 2.2 Implemented Architectural Fix
1. **Frontend Token Propagation (`frontend/src/services/pulse.ts`):**
   - Refactored `downloadPulseReportPdf` to use `AuthService.getToken()` and `nexus_access_token` fallback.
   - Injected mandatory headers: `Authorization: Bearer <token>`, `X-Business-ID`, and `X-API-Key`.
   - Added response parsing to catch non-200 responses as JSON and display human-readable error messages.
   - Implemented `downloadPublicPulseReportPdf(token, filename)` for token-authorized public link downloads.
2. **Backend Multi-Tenant & Token Security (`backend/app/api/v1/endpoints/pulse.py` & `service.py`):**
   - Strictly enforced tenant isolation: accessing a report belonging to another business raises `PermissionError`, returned as `HTTP 403 Forbidden`.
   - Missing reports or missing PDF artifacts raise `FileNotFoundError`, returned as `HTTP 404 Not Found`.
   - Expired public share tokens raise `ValueError("Report access token has expired")`, returned as `HTTP 410 Gone`.
   - Exposed dedicated `@router.get("/public/reports/{token}/pdf")` endpoint enabling secure, expiring public link downloads without session credentials.

---

## 3. Section B — Report Language, Provenance & Estimation Transparency

### 3.1 Elimination of Contradictory Statements
Previously, `PulseInsightEngine._compose_executive_summary` hardcoded the phrase:
`"Data completeness is certified under status '{wm_status}'"`.
When run for the Northstar Fashion & Retail sandbox (which has watermark status `unverified_missing`), the engine produced the oxymoronic narrative:
*"Data completeness is certified under status 'unverified_missing'"*.

### 3.2 Corrective Disclosures Implemented
1. **Unverified Completeness Notice:**
   - When watermark status is not `certified` or `verified_complete`, the narrative now explicitly states:
     `"Source completeness is UNVERIFIED (watermark status: 'unverified_missing'). Reporting must be interpreted as diagnostic and provisional until signed period certification."`
   - All references to "certified" are withheld until authoritative certification manifests exist.
2. **Deterministic Sales Baseline Labeling:**
   - Metric titles and executive narrative explicitly label data as `"Sales Baseline (Stored Synthetic Records)"` when running against sandbox or demo businesses.
3. **Gross Margin Methodology Transparency:**
   - The Northstar sandbox database stores completed transactions with total amounts but without child `sale_items` rows.
   - The engine automatically falls back to `catalog_average_markup`. Across the 12 active catalog products, the average unit cost ratio is 0.40 ($48.00 unit cost / $120.00 selling price), producing a derived estimated gross margin of 60.0%.
   - The narrative and Section 7 of the generated PDF explicitly disclose:
     `"Gross margin (60.0%) is estimated using catalog-average-markup due to unaggregated line-item costs in stored sales records."`

---

## 4. Section C — Complete Verification of October 2025 Database Evidence

All displayed numbers in the October 2025 Northstar Fashion & Retail report were verified against raw PostgreSQL records in `nexus_staging_db`:

| Metric | Displayed Value | Authoritative Database Evidence | Status |
| :--- | :--- | :--- | :--- |
| **Gross Commercial Revenue** | **$3,396.60** | Sum of `total_amount` for 7 completed orders in Oct 2025 | Deterministic Match |
| **Completed Orders** | **7** | Count of orders with `status = 'completed'` | Deterministic Match |
| **Average Order Value (AOV)** | **$485.23** | $3,396.60 / 7 completed orders = $485.2285 | Deterministic Match |
| **Prior Period Revenue (Sep 2025)** | **$4,379.40** | Sum of `total_amount` for 12 completed orders in Sep 2025 | Deterministic Match |
| **Revenue Change %** | **-22.4%** | `($3,396.60 - $4,379.40) / $4,379.40 = -22.44%` | Deterministic Match |
| **Active Transacting Buyers** | **7** | Distinct customer accounts transacting in October 2025 | Deterministic Match |
| **Repeat Buyer Share** | **85.7%** | 6 of 7 active buyers had prior purchase history (6 / 7 = 85.71%) | Deterministic Match |
| **Customer Churn Exposure** | **$17,150.40** | 12 repeat accounts in Critical (9) or High (3) churn tiers | Deterministic Match |
| **Gross Margin %** | **60.0% (Est.)** | 1.0 - (catalog average cost $48 / catalog price $120) = 60.0% | Method Verified |

---

## 5. Section D — Duplicate Report Cause & Idempotency Implementation

### 5.1 Root Cause of Duplicate Reports
Three duplicate October reports were previously generated within seconds of each other.
- **Root Cause:** ReportLab compiles complex 8-section PDF documents with embedded charts and cryptographic hashing synchronously, taking 20–30 seconds. The frontend **Generate Report** button remained active during processing, allowing managers to click repeatedly, spawning redundant report generation tasks.

### 5.2 Preservation of Historical Records
In compliance with non-destructive audit rules, all existing historical report rows in `pulse_generated_reports` were preserved without modification or deletion.

### 5.3 Idempotency Controls Implemented
1. **Frontend UI Lock & Idempotency Key (`PulsePage.tsx`):**
   - The Generate button is disabled immediately upon click, displaying a spinning loader and `"Generating Report..."` message.
   - Generates a UUID v4 `idempotency_key` and attaches it to the request payload.
2. **Backend Deduplication Window (`PulseService.generate_report`):**
   - Checks for existing reports matching the client `idempotency_key`.
   - Checks for existing reports matching the same business, report type, and date window generated within the past 5 minutes.
   - If a matching report exists and `force_regenerate=False`, returns the existing report instantly without redundant re-compilation.

---

## 6. Section E — Verification Results & Operational Sign-off

### 6.1 Pytest Test Suite Results
Executed:
`backend\.venv\Scripts\python.exe -m pytest backend/tests/test_pulse_management_intelligence.py backend/tests/test_pulse_channel_settings.py -v`

```
collected 17 items

backend/tests/test_pulse_management_intelligence.py::test_kpi_catalogue_computations_and_integrity PASSED [  5%]
backend/tests/test_pulse_management_intelligence.py::test_insight_engine_categorization_and_narrative PASSED [ 11%]
backend/tests/test_pulse_management_intelligence.py::test_pulse_pdf_generator_integrity PASSED [ 17%]
backend/tests/test_pulse_management_intelligence.py::test_scheduler_calculations_and_execution PASSED [ 23%]
backend/tests/test_pulse_management_intelligence.py::test_notification_channel_validation_and_opt_out PASSED [ 29%]
backend/tests/test_pulse_management_intelligence.py::test_multi_tenant_isolation_and_token_expiry PASSED [ 35%]
backend/tests/test_pulse_management_intelligence.py::test_unverified_watermark_warning_in_pulse_report PASSED [ 41%]
backend/tests/test_pulse_management_intelligence.py::test_fastapi_pulse_endpoints PASSED [ 47%]
backend/tests/test_pulse_management_intelligence.py::test_scheduler_persistence_and_timezone_handling PASSED [ 52%]
backend/tests/test_pulse_management_intelligence.py::test_delivery_retry_and_audit_failure_recovery PASSED [ 58%]
backend/tests/test_pulse_channel_settings.py::test_channel_statuses_default PASSED [ 64%]
backend/tests/test_pulse_channel_settings.py::test_configure_email_mailpit_zero_cost PASSED [ 70%]
backend/tests/test_pulse_channel_settings.py::test_configure_email_custom_smtp PASSED [ 76%]
backend/tests/test_pulse_channel_settings.py::test_configure_and_disconnect_telegram PASSED [ 82%]
backend/tests/test_pulse_channel_settings.py::test_configure_and_disconnect_whatsapp PASSED [ 88%]
backend/tests/test_pulse_channel_settings.py::test_destination_validation PASSED [ 94%]
backend/tests/test_pulse_channel_settings.py::test_mailpit_dispatch_mocked_smtp PASSED [100%]

======================= 17 passed, 1 warning in 12.03s =======================
```

### 6.2 Frontend Type-Check & Production Build
- `npm run type-check`: Passed (`tsc --noEmit`, exit code 0).
- `npm run build`: Production build successful in 21.21s (`dist/assets/index-CqxS5_DL.js`, `dist/assets/index-DipoC2lS.css`).
- Container Deployment: Assets copied to `nexus_frontend_staging:/usr/share/nginx/html/` and Nginx reloaded successfully.

### 6.3 Live Health Checks
- Backend API (`http://127.0.0.1:8001/api/v1/health`): `status: "healthy"`, database latency: `0.73ms`.
- Frontend UI (`http://127.0.0.1:3001`): `HTTP/1.1 200 OK`.
- Mailpit (`http://127.0.0.1:8025`): Operational.

---

## 7. Deliverable File Reference
- Technical report: `docs/reports/nexus_pulse_report_integrity_and_pdf_repair.md`
- Frontend Service: `frontend/src/services/pulse.ts`
- Frontend Page: `frontend/src/pages/PulsePage.tsx`
- Backend Router: `backend/app/api/v1/endpoints/pulse.py`
- Backend Service: `backend/app/analytics/pulse/service.py`
- Backend Insights: `backend/app/analytics/pulse/insights.py`
- Backend PDF Generator: `backend/app/analytics/pulse/pdf_generator.py`
- Backend Schemas: `backend/app/schemas/pulse.py`
- Pytest Suite: `backend/tests/test_pulse_management_intelligence.py`

