"""NEXUS Live Merchant Pilot Hardening — Database-Level Audit Immutability Triggers.

Revision ID: 026_phase1l_live_pilot_hardening
Revises: 025_phase1k4_compliance_retention_and_audit
Create Date: 2026-11-18

Adds on PostgreSQL:
- Database-engine trigger function `nexus_prevent_audit_mutation()` that unconditionally
  raises an exception on any direct SQL UPDATE or DELETE attempt.
- BEFORE UPDATE OR DELETE triggers on:
    1. `governance_audit_events` (`trg_governance_audit_events_immutable`)
    2. `decision_audit_events` (`trg_decision_audit_events_immutable`)

Note: SQLite does not use PL/pgSQL trigger functions; ORM-level immutability listeners
remain enforced across all dialects.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "026_phase1l_live_pilot_hardening"
down_revision: Union[str, None] = "025_phase1k4_compliance_retention_and_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        return

    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())

    op.execute(
        """
        CREATE OR REPLACE FUNCTION nexus_prevent_audit_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION
                'Audit ledger table "%" is strictly append-only: % operations are prohibited by database policy.',
                TG_TABLE_NAME,
                TG_OP
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )

    if "governance_audit_events" in tables:
        op.execute(
            "DROP TRIGGER IF EXISTS trg_governance_audit_events_immutable ON governance_audit_events;"
        )
        op.execute(
            """
            CREATE TRIGGER trg_governance_audit_events_immutable
            BEFORE UPDATE OR DELETE ON governance_audit_events
            FOR EACH ROW
            EXECUTE FUNCTION nexus_prevent_audit_mutation();
            """
        )

    if "decision_audit_events" in tables:
        op.execute(
            "DROP TRIGGER IF EXISTS trg_decision_audit_events_immutable ON decision_audit_events;"
        )
        op.execute(
            """
            CREATE TRIGGER trg_decision_audit_events_immutable
            BEFORE UPDATE OR DELETE ON decision_audit_events
            FOR EACH ROW
            EXECUTE FUNCTION nexus_prevent_audit_mutation();
            """
        )


def downgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        return

    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())

    if "governance_audit_events" in tables:
        op.execute(
            "DROP TRIGGER IF EXISTS trg_governance_audit_events_immutable ON governance_audit_events;"
        )

    if "decision_audit_events" in tables:
        op.execute(
            "DROP TRIGGER IF EXISTS trg_decision_audit_events_immutable ON decision_audit_events;"
        )

    op.execute("DROP FUNCTION IF EXISTS nexus_prevent_audit_mutation();")
