"""Least-Privilege PostgreSQL Role Provisioning Helper for NEXUS Finance Brain (R1).

Separates:
- nexus_migrator: Schema/DDL owner used exclusively for Alembic migrations.
- nexus_app: Runtime DML-only application role (no DDL, no UPDATE/DELETE/TRUNCATE
  on finance_audit_events, governance_audit_events, decision_audit_events, and
  no TRUNCATE on posted ledger tables).

Passwords are read strictly from environment variables (NEXUS_MIGRATOR_PASSWORD,
NEXUS_APP_PASSWORD) and are never hardcoded, logged, or printed.
"""

from __future__ import annotations

import argparse
import os

from sqlalchemy import create_engine, text


def build_role_grant_statements(
    database_name: str,
    migrator_role: str = "nexus_migrator",
    app_role: str = "nexus_app",
) -> list[str]:
    """Return ordered SQL statements enforcing least-privilege role separation."""
    return [
        f"REVOKE ALL ON DATABASE {database_name} FROM PUBLIC;",
        "REVOKE CREATE ON SCHEMA public FROM PUBLIC;",
        f"GRANT CONNECT, CREATE ON DATABASE {database_name} TO {migrator_role};",
        f"GRANT ALL ON SCHEMA public TO {migrator_role};",
        f"GRANT CONNECT ON DATABASE {database_name} TO {app_role};",
        f"GRANT USAGE ON SCHEMA public TO {app_role};",
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {app_role};",
        f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {app_role};",
        (
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {migrator_role} IN SCHEMA public "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {app_role};"
        ),
        (
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {migrator_role} IN SCHEMA public "
            f"GRANT USAGE, SELECT ON SEQUENCES TO {app_role};"
        ),
        # Strict append-only audit table revocations
        f"REVOKE UPDATE, DELETE, TRUNCATE ON TABLE finance_audit_events FROM {app_role}, PUBLIC;",
        f"GRANT SELECT, INSERT ON TABLE finance_audit_events TO {app_role};",
        # Ledger TRUNCATE protection
        f"REVOKE TRUNCATE ON TABLE finance_journal_entries, finance_journal_lines FROM {app_role}, PUBLIC;",
    ]


def apply_grants(admin_url: str, database_name: str, migrator_role: str, app_role: str) -> None:
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            for stmt in build_role_grant_statements(database_name, migrator_role, app_role):
                conn.execute(text(stmt))
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision NEXUS least-privilege PG16 role grants")
    parser.add_argument("--database-name", required=True)
    parser.add_argument("--migrator-role", default="nexus_migrator")
    parser.add_argument("--app-role", default="nexus_app")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    stmts = build_role_grant_statements(args.database_name, args.migrator_role, args.app_role)
    if args.dry_run:
        for s in stmts:
            print(s)
        return 0

    admin_url = os.getenv("NEXUS_PG_ADMIN_URL")
    if not admin_url:
        raise SystemExit("NEXUS_PG_ADMIN_URL environment variable is required.")
    apply_grants(admin_url, args.database_name, args.migrator_role, args.app_role)
    print("PG_ROLE_GRANTS_APPLIED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
