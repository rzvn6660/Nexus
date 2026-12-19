# WP-18: Reporting Data Quality & Reconciliation Report

**Endpoint:** `GET /api/v1/finance/intelligence/{business_id}/data-quality`
**Service:** `ManagementIntelligenceService.evaluate_data_quality`

## Reconciliation Checks Implemented

| Check Key | Description | Pass Condition |
|---|---|---|
| `trial_balance_balanced` | Total posted GL debits equal total posted GL credits as of `as_of_date` | `abs(total_dr - total_cr) <= 0.0001` |
| `ar_subledger_to_gl` | Open AR subledger (`ISSUED`, `OVERDUE`, `PARTIALLY_PAID` invoices) vs GL `1100` | `abs(subledger - gl_1100) <= 0.01` |
| `ap_subledger_to_gl` | Open AP subledger (`APPROVED`, `PARTIALLY_PAID` vendor bills) vs GL `2010` | `abs(subledger - gl_2010) <= 0.01` |
| `customer_advances_to_gl` | Unapplied customer advance balances vs GL `2150` | `abs(subledger - gl_2150) <= 0.01` |
| `vendor_prepayments_to_gl` | Unapplied vendor prepayment balances vs GL `1310` | `abs(subledger - gl_1310) <= 0.01` |
| `bank_reconciliation_status` | Unmatched bank statement lines | `WARN` if `unmatched_count > 0`, else `PASS` |

## Draft & Voided Exclusion Guarantee
- Draft invoices (`DRAFT`) and voided invoices (`VOIDED`) do **not** post to the GL and are excluded from AR subledger totals and `invoiced_sales_total`.
- Verified in `test_wp18_gl_reconciled_management_intelligence_kpis_and_rbac`: creating a `999.00` DRAFT invoice leaves GL revenue at `500.0000`, AR control `1100` at `500.0000`, and `data_quality.overall_status == "PASS"`.
