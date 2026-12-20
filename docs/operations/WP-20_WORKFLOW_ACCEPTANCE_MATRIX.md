# WP-20 — Workflow Acceptance Matrix

| Scope | Workflow Tested | Environment | Result |
|---|---|---|---|
| WP-20A | Customer (`5629`), Supplier (`852cffc4-...`), Product (`886`) create/edit/search, duplicate `422`, Viewer `403` | Staging (`WP20-*-170622`) | **PASS** |
| WP-20B | Quotation `03cd95ee-...` create -> PATCH edit (`315.00 AED`, 5% VAT `0.05`) -> Maker `403` -> Checker approve -> Accept -> SO `c7ea5287-...` -> Checker approve -> DRAFT Invoice `591ea486-...` -> Customer statement (`0.0000`) | Staging | **PASS** |
| WP-20C | PO `657c4f25-...` -> Checker approve -> Partial GRN (`e71be775-...`, qty 2) + Remaining GRN (`45cd7c95-...`, qty 2) -> DRAFT Bill `aa20cd5f-...` -> 3-way match `MATCHED` (`grn_count=2`, `exceptions=[]`) -> Supplier statement (`0.0000`) | Staging | **PASS** |
| WP-20D | Disposable draft invoice `67520c24-...` edit + cancel (`200`), payment/advance/prepayment list endpoints (`200`); partial/full allocation & settlement | Staging + Isolated `pytest` (`test_wp15`, `test_wp16`, `test_wp17`: `8/8`) | **PASS** |
| WP-20E | Bank account & reconciliation session list (`200`); statement import, multi-match, exclusion, duplicate detection, Maker/Checker close | Staging + Isolated `pytest` (`test_wp16`, `test_wp17`) | **PASS** |
| WP-20F | Trial Balance, Income Statement, Balance Sheet, Cash Flow, Management Summary, 10 KPIs, Data Quality (`PASS`) | Staging + SQL | **PASS** |
| WP-20G | Owner, Admin/Checker, Viewer RBAC & cross-tenant `403` | Staging | **PASS** |
| WP-20H | Playwright across Owner, Admin, Viewer (1440x900) & Viewer Mobile (390x844): 0 console/page/5xx/403 errors | Staging UI | **PASS** |
