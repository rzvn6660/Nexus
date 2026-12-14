# WP-5C.1 — Staging Migration Role & Privilege Inspection (STOPPED)

**Date:** 2026-12-14
**Target Database:** `nexus_staging_db` (`nexus_postgres_staging`)
**Current Revision:** `041_finance_ws1_fx_tax_accruals` (unchanged)
**Outcome:** **STOPPED** — `nexus_staging_user` does not exist in `nexus_postgres_staging`; the actual schema-owner / migration role is `nexus_migrator`.

---

## 1. Observed PostgreSQL Roles, Ownership & Privileges

| Object | Observed Owner / Privileges |
| --- | --- |
| **Roles (`\du`)** | `nexus_app` (`No inheritance`), `nexus_migrator`, `postgres` (`Superuser`) — `nexus_staging_user` **does not exist** |
| **Database `nexus_staging_db`** | Owner: `nexus_migrator` |
| **Schema `public` (`\dn+`)** | `nexus_migrator=UC/pg_database_owner` (USAGE + CREATE); `nexus_app=U/pg_database_owner` (USAGE only) |
| **Tables (`alembic_version`, `finance_invoices`, `finance_vendor_bills`)** | Owner: `nexus_migrator` |
| **Default Privileges (`\ddp`)** | `Owner=nexus_migrator, Schema=public, Type=table -> nexus_app=arwd/nexus_migrator` (`INSERT`, `SELECT`, `UPDATE`, `DELETE`); `Type=sequence -> nexus_app=rU/nexus_migrator` |

---

## 2. Why Execution Stopped

- WP-5C.1 specified `nexus_staging_user` as the migration role, but `psql -U nexus_staging_user -d nexus_staging_db` failed with `FATAL: role "nexus_staging_user" does not exist`.
- `infra/staging/staging.env` only configures `POSTGRES_USER=nexus_app` and does not include `nexus_migrator` credentials.
- Per WP-5C.1 stop rules, no role ownership or privileges were modified, and migration `042` was not run.
- Note: Because `\ddp` already grants `nexus_app=arwd/nexus_migrator` on future tables created by `nexus_migrator`, running `alembic upgrade head` as `nexus_migrator` will automatically grant `nexus_app` the required least-privilege DML permissions without changing `nexus_app` privileges.

---

## 3. Required Next Action

Authorize executing `alembic upgrade head` (`041` → `042`) against `nexus_staging_db` using **`nexus_migrator`** (with `nexus_migrator` credentials supplied via environment variable, or local container socket if authorized).
