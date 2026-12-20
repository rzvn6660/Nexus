# WP-22 — UAE Tax Configuration Review (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)

**Target Table:** `finance_tax_policies` | **Current Pilot Rows:** `0`

| Parameter | Verified Schema / Convention | Proposed Value | Status |
|---|---|---|---|
| `jurisdiction` | `varchar(32)` | `UAE` | Verified |
| `tax_type` | `varchar(32)` | `VAT` | Verified |
| `rate` | `numeric(7,6)` with `CHECK (rate >= 0 AND rate <= 1)` | `0.050000` (5% decimal fraction, NOT `5.00`) | **Awaiting written tax approval** |
| `output_tax_account_code` | `varchar(32)` | `2210` (`Sales Tax / VAT Output Payable`, `LIABILITY`) | Verified in `finance_accounts` |
| `input_tax_account_code` | `varchar(32)` | `2220` (`Sales Tax / VAT Input Recoverable`, `ASSET`) | Verified in `finance_accounts` |
| `effective_from` | `date` | `2027-01-01` (or UAE registration date) | **Awaiting TRN / FTA evidence** |
| `gazette_reference` / `evidence_reference` | `varchar` | UAE Federal Decree-Law No. 8 of 2017 / FTA TRN certificate | **Missing** |

Note: No tax policy was created in staging because WP-22 prohibits assuming tax rates or creating policies without approved evidence.
