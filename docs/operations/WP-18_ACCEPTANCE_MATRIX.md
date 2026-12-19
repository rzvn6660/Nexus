# WP-18: Acceptance Matrix

| # | Requirement | Verification Method | Result |
|---|---|---|---|
| 1 | GL-grounded Management Summary (`revenue`, `opex`, `net_profit`, `AR`, `2150`, `cash`) | `test_wp18_gl_reconciled_management_intelligence_kpis_and_rbac` + SQL `SUM(dr)==SUM(cr)` | **PASS** |
| 2 | Draft documents excluded from GL & AR reconciliation | `999.00` DRAFT invoice in WP-18 test; `data_quality.overall_status == "PASS"` | **PASS** |
| 3 | Empty/unconfigured business graceful handling (`null` ratios, zero fallback prohibition) | `test_wp18_empty_business_returns_zero_and_null_ratios_safely` | **PASS** |
| 4 | Approved budget listing & variance integration | `POST /budgets`, `/approve`, `GET /budgets`, `management-summary` | **PASS** |
| 5 | KPI Catalogue (10 standardized KPIs with formulas) | `GET /kpi-catalogue` in WP-18 test | **PASS** |
| 6 | Deterministic 30-day cash forecast (zero external LLM) | `cash_forecast.status == "AVAILABLE"`, `expected_ar_receipts == 500.0000` | **PASS** |
| 7 | RBAC & Cross-Tenant Isolation (Viewer allowed read, cross-tenant `403`) | WP-18 test + `test_r0_finance_authorization_and_identity.py` (7/7) | **PASS** |
| 8 | Route inventory & regression suites (`WP-17`, `WP-16`, `R0`, `config`) | `pytest` 25/25 passed; `ruff check` passed | **PASS** |
| 9 | Frontend Management BI UI & type-check / production build | `npm run type-check && npm run build` exited 0 (2,355 modules) | **PASS** |
| 10 | Live staging deployment & browser acceptance | Deferred pending CI & separate deployment authorization | **PENDING** |
