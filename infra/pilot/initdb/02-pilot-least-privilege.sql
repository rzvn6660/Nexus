-- ==============================================================================
-- NEXUS Controlled Live Pilot — Least-Privilege PostgreSQL Runtime Role Setup
--
-- Separation of duties:
--   1. `nexus_pilot_admin` (owner/migration role): runs Alembic migrations and
--      offline backup/restore maintenance ONLY. Never used by API/scheduler pods.
--   2. `nexus_pilot_app` (runtime application role): non-superuser, NOSUPERUSER,
--      NOCREATEDB, NOCREATEROLE.
--      - Standard CRUD on business/domain tables.
--      - STRICTLY APPEND-ONLY (SELECT, INSERT only) on `governance_audit_events`
--        and `decision_audit_events` (UPDATE, DELETE, TRUNCATE explicitly revoked,
--        backed by Migration 026 BEFORE UPDATE/DELETE engine triggers).
--      - NO DELETE / TRUNCATE on `merchant_authorization_records` (statutory evidence).
--
-- Apply AFTER running `alembic upgrade head` (revision 026+):
--   psql -U nexus_pilot_admin -d nexus_pilot_db \
--        -v app_password="'<CSPRNG_APP_PASSWORD>'" \
--        -f infra/pilot/initdb/02-pilot-least-privilege.sql
-- ==============================================================================

\if :{?app_password}
\else
  \echo 'ERROR: Must supply -v app_password="''<CSPRNG_PASSWORD>''"'
  \quit 1
\endif

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexus_pilot_app') THEN
        CREATE ROLE nexus_pilot_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END
$$;

ALTER ROLE nexus_pilot_app WITH PASSWORD :app_password;

-- Restrict public schema DDL
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO nexus_pilot_app;

-- Grant standard DML on operational tables and sequences
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO nexus_pilot_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO nexus_pilot_app;

-- Enforce database-level append-only privilege boundary on audit ledgers
REVOKE UPDATE, DELETE, TRUNCATE ON TABLE governance_audit_events FROM nexus_pilot_app;
REVOKE UPDATE, DELETE, TRUNCATE ON TABLE decision_audit_events FROM nexus_pilot_app;

-- Protect statutory legal authorization evidence from physical deletion
REVOKE DELETE, TRUNCATE ON TABLE merchant_authorization_records FROM nexus_pilot_app;

-- Protect Alembic migration history from runtime tampering
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE alembic_version FROM nexus_pilot_app;
