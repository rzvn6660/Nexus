# WP-20 — Usability & Issue Register

## 1. Playwright Usability Summary
Tested on `http://127.0.0.1:3001` across `owner` (1440x900), `admin` (1440x900), `viewer` (1440x900), and `viewer_mobile` (390x844) covering `/finance` overview, `Management BI` (all 4 subviews), `Financial Statements`, and `Invoices`:
- **Console errors:** `0` across all 4 profiles.
- **Page errors:** `0` across all 4 profiles.
- **HTTP 5xx:** `0` across all 4 profiles.
- **HTTP 403:** `0` across all 4 profiles (including `viewer` and `viewer_mobile`).
- **Fallback literals (`105,600`, `82.50`, `68,400`):** `0` occurrences; zero-denominator ratios display `Unavailable`.

## 2. Issue Register
| ID | Severity | Area | Observation | Status |
|---|---|---|---|---|
| WP20-01 | P3 | Commercial API (`tax_rate`) | `tax_rate` expects decimal fraction (`"0.05"` for 5% VAT, not `"5.00"`). UI labels/hints should remain clear so operators do not enter `5.00` (500%). | Documented (no blocker) |
| WP20-02 | P3 | Pilot Balances | Pilot business has `0` opening balances / posted journals; positive DSO/DPO/margin % on live staging await authorized opening-balance load. | Expected for pre-cutover pilot |

- **P0 (Critical):** 0
- **P1 (Pilot Blocker):** 0
- **P2 (Workflow/Usability):** 0
- **P3 (Enhancement/Note):** 2
