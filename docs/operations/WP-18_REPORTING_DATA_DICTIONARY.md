# WP-18: Reporting Data Dictionary

**Source:** `GET /api/v1/finance/intelligence/{business_id}/management-summary`

## 1. `financial_overview`
| Field | Type | Accounting Source / Rule |
|---|---|---|
| `revenue` | Decimal string | `FinancialStatementService.generate_income_statement(...).primary.(net_revenue + other_income)` |
| `cost_of_sales` | Decimal string | `primary.cogs` (Account `5010`) |
| `gross_profit` | Decimal string | `primary.gross_profit + primary.other_income` |
| `gross_margin_pct` | Decimal string \| `null` | `(gross_profit / revenue) * 100` |
| `operating_expenses` | Decimal string | `primary.total_operating_expenses` |
| `operating_profit` | Decimal string | `primary.operating_income_ebit + primary.other_income` |
| `operating_margin_pct` | Decimal string \| `null` | `(operating_profit / revenue) * 100` |
| `net_profit` | Decimal string | `primary.net_income` |
| `net_margin_pct` | Decimal string \| `null` | `(net_profit / revenue) * 100` |
| `total_assets`, `current_assets` | Decimal string | `FinancialStatementService.generate_balance_sheet(...).assets` |
| `total_liabilities`, `current_liabilities` | Decimal string | `generate_balance_sheet(...).liabilities` |
| `equity` | Decimal string | `generate_balance_sheet(...).equity.total_equity` |
| `cash_and_bank` | Decimal string | Posted GL balance sum for `AccountSubtype.CASH_AND_EQUIVALENTS` |
| `accounts_receivable` | Decimal string | Posted GL balance on control account `1100` |
| `accounts_payable` | Decimal string | Posted GL balance on control account `2010` |
| `customer_advances_2150` | Decimal string | Posted GL balance on liability control account `2150` |
| `vendor_prepayments_1310` | Decimal string | Posted GL balance on asset control account `1310` |
| `working_capital` | Decimal string | `current_assets - current_liabilities` |
| `current_ratio`, `quick_ratio` | Decimal string \| `null` | `current_assets / current_liabilities`, `(cash_and_bank + accounts_receivable) / current_liabilities` |
| `operating_cash_flow` | Decimal string | `generate_cash_flow_statement(...).cash_flows_from_operating_activities.net_cash_from_operating_activities` |

## 2. `business_performance`
| Field | Source / Rule |
|---|---|
| `sales_orders_count`, `sales_orders_total` | `SalesOrder` excluding `CANCELLED` within `[start_date, end_date]` |
| `invoiced_sales_count`, `invoiced_sales_total` | `Invoice` excluding `DRAFT` and `VOIDED` within `[start_date, end_date]` |
| `sales_pipeline_total` | Open `SalesOrder` (`DRAFT`, `CONFIRMED`, `APPROVED`) |
| `purchase_commitments_total` | Open `PurchaseOrder` (`DRAFT`, `APPROVED`, `PARTIALLY_RECEIVED`) |
| `top_customers`, `top_suppliers` | Top 5 by non-draft, non-voided invoice/bill totals |

## 3. `cash_forecast`
| Field | Source / Rule |
|---|---|
| `status` | `AVAILABLE` |
| `horizon_days` | `30` |
| `current_cash_actual` | `cash_and_bank` |
| `expected_ar_receipts` | Sum of `Invoice.balance_due` for `ISSUED`, `OVERDUE`, `PARTIALLY_PAID` |
| `expected_ap_payments` | Sum of `VendorBill.balance_due` for `APPROVED`, `PARTIALLY_PAID` |
| `projected_cash_position` | `current_cash_actual + expected_ar_receipts - expected_ap_payments` |
