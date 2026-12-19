# WP-18: NEXUS Management KPI Catalogue

**Source:** `GET /api/v1/finance/intelligence/{business_id}/kpi-catalogue`
**Service:** `ManagementIntelligenceService.get_kpi_catalogue` (`backend/app/services/finance/management_intelligence_service.py`)

| # | KPI Key | Label | Formula | Unit | Availability Rule |
|---|---|---|---|---|---|
| 1 | `revenue` | Recognized Revenue | `GL(net_revenue + other_income)` for period | Currency | Always `0.0000` when no posted revenue |
| 2 | `gross_margin_pct` | Gross Margin % | `(Gross Profit / Revenue) * 100` | `%` | `Unavailable` (`null`) when `Revenue == 0` |
| 3 | `operating_margin_pct` | Operating Margin % | `(Operating Profit / Revenue) * 100` | `%` | `Unavailable` (`null`) when `Revenue == 0` |
| 4 | `net_margin_pct` | Net Margin % | `(Net Profit / Revenue) * 100` | `%` | `Unavailable` (`null`) when `Revenue == 0` |
| 5 | `cash_and_bank` | Cash & Bank Balance | Sum of posted GL balances across `CASH_AND_EQUIVALENTS` accounts as of `end_date` | Currency | `0.0000` if no cash postings |
| 6 | `working_capital` | Net Working Capital | `Current Assets - Current Liabilities` as of `end_date` | Currency | Always computed from Balance Sheet |
| 7 | `current_ratio` | Current Ratio | `Current Assets / Current Liabilities` | Ratio (`x`) | `Unavailable` (`null`) when `Current Liabilities == 0` |
| 8 | `dso_days` | Days Sales Outstanding (DSO) | `(AR Control 1100 / Revenue) * period_days` | Days | `Unavailable` (`null`) when `Revenue <= 0` |
| 9 | `dpo_days` | Days Payable Outstanding (DPO) | `(AP Control 2010 / COGS) * period_days` | Days | `Unavailable` (`null`) when `COGS <= 0` |
| 10 | `projected_cash_30d` | 30-Day Projected Cash | `Cash & Bank + Open AR - Open AP` | Currency | Deterministic; zero external LLM |
