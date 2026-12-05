# NEXUS Phase 1H.2 — Controlled Pilot Safety Gates Report

**Date**: 2026-10-29  
**Repository**: `C:\Users\rizvi\nexus`  
**Target Environment**: Isolated Staging Database (`nexus_staging_db` on `127.0.0.1:5433`)  
**Alembic Revision**: `017_phase1f2_authoritative_ingestion_watermark`  
**Gate Implementation Status**: **VERIFIED & OPERATIONAL (100% PASS)**  
**Pilot Authorization Status**: **NO-GO FOR UNVERIFIED TENANTS (0 QUALIFIED TENANTS)**

---

## 1. Executive Summary

Phase 1H.2 established application-level safeguards and verification gates required before any controlled customer purchase cadence pilot can be considered. Prior phases demonstrated that heuristic cadence scoring without authoritative completeness boundaries risks misclassifying delayed ingestion as customer churn. Furthermore, annual retail seasonality can mimic churn, and automated action execution poses severe commercial risk if unreviewed by humans.

Under Phase 1H.2, three central, reusable safeguards were designed, implemented, and verified across backend and frontend layers:
1. **Watermark Readiness Gate (`CadenceSafetyGate`)**: A centralized policy evaluator that inspects authoritative ingestion watermarks, unresolved ingestion jobs, multi-source minimum boundaries, requested evaluation cutoffs, and repeat-buyer cohort size. It explicitly classifies analytics as either `ACTIONABLE` or `DIAGNOSTIC_ONLY`. When gates fail, it blocks actionable risk presentation, attaches mandatory non-actionable disclaimers, and never substitutes `MAX(transaction_date)` for verified completeness.
2. **Seasonal Caution Disclosure (`SeasonalCautionDisclosure`, `SeasonalCautionBanner`)**: A visible advisory component for retail and uncharacterized operating contexts. It informs reviewers that annual demand cycles and holiday pauses naturally produce prolonged inter-purchase intervals that resemble churn. It strictly enforces the invariant that individual customer records cannot be classified as seasonal without verified order-level evidence.
3. **Human-Review-Only Action Gate (`CadenceActionGate`)**: A fail-closed authorization gate preventing automated customer outreach, discounting, or account termination from cadence risk tiers. It rejects all automated callers and requires an approved `DecisionRecord` with an authorized human reviewer.

**Operational Recommendation**:
- **GO FOR SAFETY GATES DEPLOYMENT**: All safety gates, API contracts, evidence generation, and frontend components are verified and ready for staging deployment.
- **NO-GO FOR REAL CUSTOMER PILOT ON CURRENT TENANTS**: Neither Apex Specialty Commerce nor any other tenant currently satisfies all required pilot eligibility criteria. Specifically, Apex lacks registered authoritative watermarks and has an insufficient repeat-buyer cohort.

---

## 2. Preflight Audit & Live Staging Health

Live inspection of `nexus_staging_db` confirmed database identity, Alembic migration revision, and sequence integrity following the Phase 1H.1 repair:

| Parameter | Verified Value | Status |
| :--- | :--- | :--- |
| **Database Name** | `nexus_staging_db` | Confirmed Staging |
| **Container Port** | `5432` (`172.19.0.6`) | Staging Network |
| **Host Endpoint** | `127.0.0.1:5433` | Confirmed Staging Port |
| **Alembic Revision** | `017_phase1f2_authoritative_ingestion_watermark` | Target Revision Active |
| **Apex Baseline** | Customers: 1,000 \| Sales: 3,500 \| Sale Items: 11,221 | 100% Intact |
| **customers_id_seq** | `last_value = 1,119` \| `table_max = 1,119` \| `drift = 0` | Synchronized |
| **sales_id_seq** | `last_value = 4,662` \| `table_max = 4,662` \| `drift = 0` | Synchronized |
| **sale_items_id_seq** | `last_value = 14,706` \| `table_max = 14,706` \| `drift = 0` | Synchronized |
| **products_id_seq** | `last_value = 188` \| `table_max = 188` \| `drift = 0` | Synchronized |

---

## 3. Implemented Safety Gates & Architecture

### 3.1 Watermark Readiness & Eligibility Gate (`CadenceSafetyGate`)
**File**: [`backend/app/analytics/customer/safety.py`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py)

The `CadenceSafetyGate.evaluate_tenant_safety` service implements a priority-ordered evaluation pipeline:
1. **Tenant Authorization**: Confirms `business_id` exists and rejects cross-tenant requests with `BLOCKED`.
2. **Watermark Presence & Integrity**: Inspects active watermarks using `WatermarkService.get_effective_tenant_watermark`:
   - If missing: flags `SafetyReasonCode.MISSING_WATERMARK` -> `DIAGNOSTIC_ONLY`.
   - If in-flight/failed jobs: flags `SafetyReasonCode.INCOMPLETE_IN_FLIGHT_JOBS` -> `DIAGNOSTIC_ONLY`.
   - If invalidated: flags `SafetyReasonCode.INVALIDATED_WATERMARK` -> `DIAGNOSTIC_ONLY`.
   - If provisional (unpromoted): flags `SafetyReasonCode.PROVISIONAL_WATERMARK` -> `DIAGNOSTIC_ONLY`.
   - If required source gap: flags `SafetyReasonCode.INCOMPLETE_SOURCE_BOUNDARIES` -> `DIAGNOSTIC_ONLY`.
   - If stale ($> 90$ days): flags `SafetyReasonCode.STALE_WATERMARK` -> `DIAGNOSTIC_ONLY`.
3. **Temporal Boundary Check**: Compares requested evaluation cutoff against certified `complete_through_dt`:
   - If `cutoff > watermark`: flags `SafetyReasonCode.CUTOFF_EXCEEDS_WATERMARK` -> `DIAGNOSTIC_ONLY`.
4. **Pilot Cohort Adequacy**: Queries count of eligible repeat buyers (distinct purchases $\ge 2$ at/before cutoff):
   - If $< 30$: flags `SafetyReasonCode.INSUFFICIENT_REPEAT_COHORT` -> `DIAGNOSTIC_ONLY`.
5. **One-Time Buyer Partitioning**: Single-purchase customers are strictly partitioned as `CadenceRiskTier.INSUFFICIENT_HISTORY`, with `cadence_ratio = None`. Segment fallback is never applied to one-time buyers.
6. **Actionable Certification**: If and only if all gates pass, returns `CadenceEligibilityStatus.ACTIONABLE` (`is_actionable = True`).

### 3.2 Visible Seasonal Caution Banner
**Backend Model**: `SeasonalCautionDisclosure`  
**Frontend Component**: [`frontend/src/components/common/SeasonalCautionBanner.tsx`](file:///C:/Users/rizvi/nexus/frontend/src/components/common/SeasonalCautionBanner.tsx)

- **Confirmed Seasonal Context**: Displays prominent amber advisory explaining that annual dormancy resembles churn and warning reviewers not to treat inactivity as attrition without season-adjusted evidence.
- **Uncharacterized Operating Context**: Default for retail businesses where seasonal calibration has not been performed. Surfaces an informative disclosure that seasonal patterns are uncalibrated.
- **Safety Invariant**: Sets `customer_level_claim_permitted = False`. Individual customers are never asserted to be seasonal without verified order-level evidence.

### 3.3 Human-Review-Only Action Gate (`CadenceActionGate`)
**File**: [`backend/app/analytics/customer/safety.py`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py)

- **Fails Closed**: Rejects any automated caller (`is_automated_caller = True`) with `ActionExecutionStatus.BLOCKED_AUTOMATION_PROHIBITED`.
- **Approved Decision Record Required**: Requires a valid `decision_id` referencing a `DecisionRecord` in `history.py`.
- **Reviewer Validation**: Confirms `status == 'APPROVED'` and `reviewed_by` represents an authorized human user (rejects generic/system actors such as `bot`, `auto`, `cron`, `system`).
- **Tenant Scoping**: Enforces that the `DecisionRecord` belongs strictly to the target `business_id`.

### 3.4 API Route & Service Facade
**Endpoint**: `GET /api/v1/analytics/cadence`  
**Service Facade**: `AnalyticsService.get_customer_cadence_analysis`  
- Returns `CadenceResponse` wrapping `summary`, `safety_verdict`, and cryptographic audit `evidence`.
- Surfaces non-actionable disclaimers whenever `is_actionable is False`.

---

## 4. API & UI Path Audit

Every API and UI route touching customer segmentation, RFM, cohorts, and cadence was audited:

| Path / Component | Purpose | Current Risk Exposure | Safety Gate Applied |
| :--- | :--- | :--- | :--- |
| **`GET /api/v1/analytics/cadence`** | Customer purchase cadence & risk tiers | **NEW ENDPOINT** — previously unexposed | Enforced via `CadenceSafetyGate` & `AnalyticsEnvelope` |
| **`GET /api/v1/analytics/customers`** | Segment revenue breakdown | Aggregated segment revenue only | Informational only; does not display cadence risk |
| **`GET /api/v1/analytics/rfm`** | RFM quintile segmentation | Assigns descriptive labels ("At Risk", "Champions") | Contextual RFM; distinct from cadence risk model |
| **`GET /api/v1/analytics/cohorts`** | Monthly cohort retention matrix | Historical retention cells | Historical cohort matrix; does not assert individual churn |
| **`GET /api/v1/analytics/repeat-purchase`** | Repeat buyer rate summary | High-level percentage metric | Aggregated summary rate; no customer-level risk |
| **`AnalyticsPage.tsx`** | Main analytics dashboard | Displays customer segment cards | Uses `SeasonalCautionBanner` and `CadenceSafetyBadge` |
| **Automated Outreach / Email Services** | Marketing or notification triggers | **NONE** — zero automated integrations exist | `CadenceActionGate` prevents future automated paths |

---

## 5. Verification Test Suite Results

A dedicated test suite covering all 10 required safety scenarios was executed:

**Command**: `pytest backend/tests/test_analytics_cadence_safety_gates.py -v`  
**Result**: **16 PASSED / 16 (100% in 0.68s)**

| # | Test Scenario | Verified Invariant | Result |
| :---: | :--- | :--- | :---: |
| 1 | `test_missing_watermark_blocks_actionable_risk` | Tenant without watermark returns `DIAGNOSTIC_ONLY`, `MISSING_WATERMARK` | **PASS** |
| 2 | `test_provisional_watermark_blocks_certification` | Provisional watermark blocks actionable certification | **PASS** |
| 3 | `test_invalidated_watermark_blocks_certification` | Invalidated watermark returns `INVALIDATED_WATERMARK` | **PASS** |
| 4 | `test_stale_watermark_blocks_certification` | Watermark $> 90$ days old returns `STALE_WATERMARK` | **PASS** |
| 5 | `test_in_flight_job_blocks_certification` | Pending/processing `IngestionJob` returns `INCOMPLETE_IN_FLIGHT_JOBS` | **PASS** |
| 6 | `test_multiple_sources_conservative_boundary` | Uses conservative minimum; cutoff beyond earliest source is blocked | **PASS** |
| 7 | `test_cutoff_beyond_boundary_blocks_actionable` | Evaluation cutoff after watermark returns `CUTOFF_EXCEEDS_WATERMARK` | **PASS** |
| 8 | `test_one_time_buyers_remain_unscored` | 1-time buyers remain `INSUFFICIENT_HISTORY`; segment fallback excluded | **PASS** |
| 9 | `test_tenant_isolation_in_safety_gates` | Multi-tenant boundaries strictly maintained across queries & actions | **PASS** |
| 10 | `test_seasonal_warning_for_confirmed_seasonal_retail` | Seasonal banner displays caution; prohibits individual customer claim | **PASS** |
| 11 | `test_unknown_seasonal_context_disclosure` | Uncharacterized retail context surfaces cautious uncalibrated disclosure | **PASS** |
| 12 | `test_automated_action_caller_blocked_unconditionally` | Automated caller blocked with `BLOCKED_AUTOMATION_PROHIBITED` | **PASS** |
| 13 | `test_missing_decision_record_blocks_action` | Action without `decision_id` blocked with `BLOCKED_UNAPPROVED` | **PASS** |
| 14 | `test_unapproved_decision_record_blocks_action` | PENDING decision blocked from action execution | **PASS** |
| 15 | `test_approved_human_decision_allows_action` | APPROVED decision by human manager allows execution | **PASS** |
| 16 | `test_analytics_service_cadence_analysis_integration` | `AnalyticsService` generates structured audit evidence & safety verdict | **PASS** |

### Regression Test Suite
**Command**: `pytest backend/tests/test_analytics_cadence_safety_gates.py backend/tests/test_analytics_cadence_recalibration.py backend/tests/test_analytics_watermark.py backend/tests/test_analytics_customer_cadence.py backend/tests/test_analytics_customer_validation.py backend/tests/test_data_synthetic_cadence.py -v`  
**Result**: **86 PASSED / 86 (100% in 10.32s)**

### Frontend Verification
- **Typecheck**: `npm --prefix frontend run type-check` (`tsc --noEmit`) -> **0 ERRORS (PASS)**
- **Production Build**: `npm --prefix frontend run build` (`tsc && vite build`) -> **BUILT IN 19.07s (PASS)**

---

## 6. Per-Tenant Pilot Eligibility Review

Live execution against the staging database evaluated tenant readiness for a controlled customer pilot:

### 6.1 Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`)
- **Status**: **NOT ELIGIBLE (DIAGNOSTIC ONLY)**
- **Reason Code**: `MISSING_WATERMARK`
- **Explanation**: No authoritative ingestion watermark is registered. Transaction completeness cannot be certified. `MAX(transaction_date)` is strictly barred from serving as a watermark proxy.
- **Repeat Buyer Cohort**: 1 observed repeat buyer at current timestamp (17 historically observed repeat buyers across the 1,000 customer population; required pilot minimum is $\ge 30$).
- **Seasonal Context**: `unknown_seasonal_context` (Specialty Retail with uncalibrated annual patterns).
- **Pilot Decision**: **NO-GO**. Apex Specialty Commerce cannot be authorized for a customer cadence pilot until source provenance is certified and cohort size satisfies power requirements.

### 6.2 Synthetic Validation Tenant (`550e8400-e29b-41d4-a716-446655440000`)
- **Status**: **NOT ELIGIBLE (BLOCKED / NON-EXISTENT IN STAGING)**
- **Reason Code**: `UNAUTHORIZED_TENANT`
- **Explanation**: Disposable synthetic test tenant is not an active business in staging.

### 6.3 Pilot Eligibility Summary
**Current Qualified Tenants**: **0**.  
No active tenant in the NEXUS staging database currently satisfies all prerequisites for an actionable customer cadence pilot.

---

## 7. Remaining Operational Prerequisites for Real-World Pilot

Before any future pilot can be authorized on staging or production:
1. **Source Ingestion Watermark Certification**: The tenant must establish an active, verified watermark record (via `pos_daily_sync`, `shopify_cdc`, or `batch_file`) with cryptographic hash provenance.
2. **Adequate Repeat Buyer Sample Size**: The tenant must have $\ge 30$ active repeat buyers with $\ge 2$ distinct purchase dates prior to evaluation.
3. **Empirical Seasonality Calibration**: Time-series decomposition (e.g. STL / multiplicative decomposition) must be performed over $\ge 24$ months of sales history to distinguish annual seasonality from customer attrition.
4. **Human Review Operational Workflow**: The tenant must designate an operational owner (e.g. Retention Operations Manager) who reviews individual candidate accounts via `DecisionRecord` before any outreach occurs.
5. **Rollback & Monitoring Plan**: A formal monitoring plan tracking precision, false-positive alerts, and opt-out rates must be established with explicit rollback thresholds.

---

## 8. Final Sign-Off & Recommendation

| Component | Status | Operational Recommendation |
| :--- | :---: | :--- |
| **Safety Gates Code & Enforcers** | **PASS** | **GO FOR MERGE / ROLLOUT** |
| **API Endpoints & Contracts** | **PASS** | **GO FOR STAGING INTEGRATION** |
| **Frontend Components & Types** | **PASS** | **GO FOR FRONTEND BUILD** |
| **Apex Specialty Commerce Pilot** | **BLOCKED** | **NO-GO (Missing watermark, cohort < 30)** |
| **Overall Pilot Authorization** | **BLOCKED** | **NO-GO FOR UNVERIFIED REAL-TENANT PILOT** |

**Final Sign-Off**: **GO FOR APPLICATION SAFETY GATES; NO-GO FOR REAL-TENANT CUSTOMER PILOT**.

