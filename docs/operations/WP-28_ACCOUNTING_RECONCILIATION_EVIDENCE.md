# WP-28 — Live PostgreSQL Accounting Reconciliation Evidence

Date: 2026-12-21
Environment: **Disposable `pgvector/pgvector:pg16` (`nexus_wp28_synth_db`, `127.0.0.1:5448`, tmpfs)**
Source Run: `backend/tests/test_wp28_postgresql_hardening.py` (**`3 passed in 10.80s`**)

---

## 1. Global General Ledger Reconciliation (`test_wp28_pg_full_lifecycle_statements_vat_and_period_close`)

Captured directly from live PostgreSQL:

```text
WP28_PG_TOTALS: posted_journals=12, total_dr=327150.0000, total_cr=327150.0000,
                vat_2210_net_cr=4400.0000, vat_2220_net_dr=200.0000, bs_assets=279500.0000
```

| Metric | Live PostgreSQL Value (AED) | Status |
|---|---|---|
| Total `POSTED` Journal Entries | `12` | Verified |
| Total Debits | `327,150.0000` | Verified |
| Total Credits | `327,150.0000` | Verified |
| Variance (`Dr − Cr`) | `0.0000` | **PASS** |
| Primary Transaction Legs (WP-25/WP-27) | `324,650.0000` | Verified |
| Reclassification/Application Journals (`CA-01` `1,500` + `VP-01` `1,000`) | `2,500.0000` | Verified |
| **Combined Total (`324,650 + 2,500`)** | **`327,150.0000`** | **Exact Match** |

*(Note: `CN-01` posts its `2,100.0000` journal on issue; manual apply allocates it to `INV-01` without posting a second GL entry.)*

---

## 2. VAT Control Account Reconciliation

| GL Account | Expected Composition (AED) | Live PostgreSQL Balance | Variance |
|---|---|---|---|
| `2210` Output VAT | OB `4,000.00` Cr + `INV-01` `500.00` Cr − `CN-01` `100.00` Dr | `4,400.0000` Cr | `0.0000` |
| `2220` Input VAT | `BILL-01` `200.00` Dr (validated `WP28_VAT_5_*` policy) | `200.0000` Dr | `0.0000` |

---

## 3. Subledger, Bank, Fixed-Asset & Financial Statement Checks

- **Balance Sheet (`2026-12-31` OB):** `Assets = 275,000.0000`, `Liabilities = 40,000.0000`, `Equity = 235,000.0000` (`0.0000` variance).
- **Balance Sheet (`2027-01-31`):** `Assets = 279,500.0000` == `Liabilities + Equity` (`0.0000` variance).
- **Income Statement (`2027-01-01`–`2027-01-31`):** HTTP `200`; Management BI net revenue = `8,000.0000` (`10,000.00 − 2,000.00` `CN-01`).
- **Cash Flow (`2027-01-01`–`2027-01-31`):** HTTP `200`.
- **Bank Recon (`1020`, `2027-01-01`–`2027-01-20`):** Opening `150,000.00` + `5,250.00` + `1,500.00` − `2,100.00` − `1,000.00` = **`153,650.0000`**; `unreconciled_difference = 0.0000`; `unmatched_count = 0`; status `APPROVED`.
- **AR / AP Subledgers (Jan 2027 documents):** `INV-01 balance_due = 1,650.0000`; `BILL-01 balance_due = 1,100.0000`; `CA-01` & `VP-01` `unapplied_balance = 0.0000`.
- **Fixed Assets:** `FA4` capitalized `12,000.0000`, P1 depreciation `1,000.0000` (idempotent repeat returned same `journal_entry_id`).
- **Pre-Close Checks (`2027-01`):**
  - GL Dr/Cr Balance: **PASS** (`327,150.0000` = `327,150.0000`, variance `0.0000`)
  - Unposted Transactions Audit: **PASS** (`Draft Journals: 0, Draft Invoices: 0, Draft Bills: 0`)
  - Opening Balances & FX Finalization: **PASS** (`0` pending)
  - Bank Reconciliation & Pending Adjustments: **PASS** (`0` pending, `0` unmatched)
  - AR/AP/FA alignment checks correctly detected unbacked synthetic OB lump sums (`45,000`, `28,000`, `-50,000/-10,000`) and blocked `force=False` close (`400`); authorized `force=True` closed `2027-01`, blocked duplicate close (`400`), blocked late bill posting (`400`), denied checker reopen (`403`), and allowed owner reopen (`200`).

---

## 4. Concurrency Reconciliation (`test_wp28_pg_concurrency_and_duplicate_protection`)

```text
WP28_RACE_CODES: ob=[200, 500], bp=[200, 500], inv_overalloc=[200, 400], bank_recon=[200, 400], total_dr=288300.0000
```

- OB `285,000.00` + Bill `1,050.00` + BP `500.00` + Invoice `1,050.00` + 1 verified Receipt `700.00` = **`288,300.0000` AED** (`Dr == Cr`, zero duplicates, zero over-allocation).
