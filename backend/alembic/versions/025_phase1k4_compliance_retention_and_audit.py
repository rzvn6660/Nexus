"""NEXUS Phase 1K.4: Compliance retention and governance audit ledger migration.

Revision ID: 025_phase1k4_compliance_retention_and_audit
Revises: 024_phase1k_merchant_authorizations
Create Date: 2026-11-16

Adds:
- Soft-deletion column deleted_at to businesses table.
- Upgrades merchant_authorization_records.business_id foreign key to ON DELETE RESTRICT
  to prevent silent cascading loss of statutory legal evidence.
- governance_audit_events table for append-only, cryptographically chained tenant audit trail.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "025_phase1k4_compliance_retention_and_audit"
down_revision: Union[str, None] = "024_phase1k_merchant_authorizations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = insp.get_table_names()

    # 1. Add deleted_at to businesses
    if "businesses" in tables:
        business_cols = [c["name"] for c in insp.get_columns("businesses")]
        if "deleted_at" not in business_cols:
            op.add_column(
                "businesses",
                sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            )
            op.create_index("ix_businesses_deleted_at", "businesses", ["deleted_at"])

    # 2. Upgrade merchant_authorization_records foreign key to RESTRICT
    if "merchant_authorization_records" in tables:
        dialect = conn.dialect.name
        if dialect == "postgresql":
            # Find existing foreign key constraint on business_id
            fks = insp.get_foreign_keys("merchant_authorization_records")
            for fk in fks:
                if fk.get("constrained_columns") == ["business_id"]:
                    name = fk.get("name")
                    if name:
                        op.drop_constraint(name, "merchant_authorization_records", type_="foreignkey")
            op.create_foreign_key(
                "fk_merchant_authorizations_business_id_businesses",
                "merchant_authorization_records",
                "businesses",
                ["business_id"],
                ["id"],
                ondelete="RESTRICT",
            )
        elif dialect == "sqlite":
            with op.batch_alter_table("merchant_authorization_records") as batch_op:
                batch_op.drop_constraint("uq_merchant_auth_biz_ref", type_="unique")
                batch_op.create_foreign_key(
                    "fk_merchant_authorizations_business_id_businesses",
                    "businesses",
                    ["business_id"],
                    ["id"],
                    ondelete="RESTRICT",
                )
                batch_op.create_unique_constraint(
                    "uq_merchant_auth_biz_ref",
                    ["business_id", "authorization_ref"],
                )

    # 3. Create governance_audit_events table
    if "governance_audit_events" not in tables:
        op.create_table(
            "governance_audit_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("business_id", sa.String(36), nullable=False),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("entity_type", sa.String(64), nullable=False),
            sa.Column("entity_id", sa.String(128), nullable=False),
            sa.Column("idempotency_key", sa.String(128), nullable=False),
            sa.Column("actor_id", sa.String(128), nullable=False),
            sa.Column("actor_role", sa.String(64), nullable=False, server_default="compliance_officer"),
            sa.Column("prev_event_hash", sa.String(64), nullable=False),
            sa.Column("event_hash", sa.String(64), nullable=False),
            sa.Column("canonical_payload", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.UniqueConstraint("business_id", "revision", name="uq_gov_audit_biz_rev"),
            sa.UniqueConstraint("business_id", "idempotency_key", name="uq_gov_audit_biz_idemp"),
        )
        op.create_index(
            "ix_governance_audit_events_business_id",
            "governance_audit_events",
            ["business_id"],
        )
        op.create_index(
            "ix_governance_audit_events_event_type",
            "governance_audit_events",
            ["event_type"],
        )
        op.create_index(
            "ix_governance_audit_events_entity",
            "governance_audit_events",
            ["entity_type", "entity_id"],
        )
        op.create_index(
            "ix_gov_audit_biz_created",
            "governance_audit_events",
            ["business_id", "created_at"],
        )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = insp.get_table_names()

    if "governance_audit_events" in tables:
        op.drop_table("governance_audit_events")

    if "merchant_authorization_records" in tables:
        dialect = conn.dialect.name
        if dialect == "postgresql":
            op.drop_constraint("fk_merchant_authorizations_business_id_businesses", "merchant_authorization_records", type_="foreignkey")
            op.create_foreign_key(
                "merchant_authorization_records_business_id_fkey",
                "merchant_authorization_records",
                "businesses",
                ["business_id"],
                ["id"],
                ondelete="CASCADE",
            )

    if "businesses" in tables:
        business_cols = [c["name"] for c in insp.get_columns("businesses")]
        if "deleted_at" in business_cols:
            op.drop_index("ix_businesses_deleted_at", "businesses")
            op.drop_column("businesses", "deleted_at")
