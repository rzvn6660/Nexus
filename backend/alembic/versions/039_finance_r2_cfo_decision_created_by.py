"""Finance Brain R2 Closure: Add missing created_by column on finance_cfo_decisions.

Revision ID: 039_finance_r2_cfo_decision_created_by
Revises: 038_finance_r1_expense_maker_checker
Create Date: 2026-12-01

Corrects the schema drift introduced in Migration 037 (which added
is_self_approved to finance_cfo_decisions but omitted created_by).
Historical records retain created_by = NULL so unknown actor attribution
remains explicitly unknown without backfill fabrication.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "039_finance_r2_cfo_decision_created_by"
down_revision: str | None = "038_finance_r1_expense_maker_checker"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table_name: str, column_name: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '3000ms';")

    if not _has_column("finance_cfo_decisions", "created_by"):
        op.add_column(
            "finance_cfo_decisions",
            sa.Column("created_by", sa.String(64), nullable=True),
        )

    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE finance_cfo_decisions DROP CONSTRAINT IF EXISTS chk_cfo_decision_maker_checker_sod;"
        )
        op.execute(
            "ALTER TABLE finance_cfo_decisions ADD CONSTRAINT chk_cfo_decision_maker_checker_sod "
            "CHECK ((approval_status NOT IN ('APPROVED', 'IMPLEMENTED')) OR created_by IS NULL "
            "OR approved_by IS NULL OR created_by != approved_by OR is_self_approved = TRUE) NOT VALID;"
        )
        op.execute(
            "ALTER TABLE finance_cfo_decisions VALIDATE CONSTRAINT chk_cfo_decision_maker_checker_sod;"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '3000ms';")
        op.execute(
            "ALTER TABLE finance_cfo_decisions DROP CONSTRAINT IF EXISTS chk_cfo_decision_maker_checker_sod;"
        )

    if _has_column("finance_cfo_decisions", "created_by"):
        with op.batch_alter_table("finance_cfo_decisions") as batch_op:
            batch_op.drop_column("created_by")
