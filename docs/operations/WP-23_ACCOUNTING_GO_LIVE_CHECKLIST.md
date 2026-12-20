# WP-23 — Accounting Go-Live Checklist (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)

| # | Go-Live Gate | Required Evidence | Current Status |
|---|---|---|---|
| 1 | Signed Opening Trial Balance (`2026-12-31`) | Signed PDF/CSV TB matching `AED` | **OPEN (P1 Blocker)** |
| 2 | Customer & Supplier Subledger Reconciliation | Open AR/AP aging schedules matching `1100` & `2010` | **OPEN (P1 Blocker)** |
| 3 | Bank Account Configuration | `finance_bank_accounts` linked to `1020` + bank statement | **OPEN (P1 Blocker)** |
| 4 | Approved UAE VAT Policy | `finance_tax_policies` (`0.050000`, `2210`/`2220`, TRN) | **OPEN (P2 Blocker)** |
| 5 | Opening-Balance Maker/Checker Approval | Balanced batch prepared by Maker, approved by Checker | **OPEN (Pending #1–#3)** |
| 6 | Independent Trial Balance Verification | `SUM(debit) == SUM(credit)` & `GET /data-quality` = `PASS` | **READY (Currently 0/0 PASS)** |
| 7 | Bank Reconciliation Readiness | `test_wp16` passed; awaiting #3 bank account row | **OPEN (Pending #3)** |
| 8 | User Access Verification | Separate Maker (`owner`), Checker (`admin`), Viewer (`viewer`) | **COMPLETE** |
| 9 | Backup & Recovery Verification | `backups/staging_pre_wp19/nexus_pilot_20261219_155549.dump.enc` (`C93F29F3...`) | **COMPLETE** |
| 10 | Accounting Policy & Activation Sign-Off | Explicit written go-live authorization | **OPEN** |
