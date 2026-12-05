"""Finance Brain R1 Closure: Expense Maker/Checker Workflow Columns.

Revision ID: 038_finance_r1_expense_maker_checker
Revises: 037_finance_r1_ledger_integrity_and_maker_checker
Create Date: 2026-12-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "038_finance_r1_expense_maker_checker"
down_revision: Union[str, None] = "037_finance_r1_ledger_integrity_and_maker_checker"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _expense_columns() -> list[sa.Column]:
    false_default = sa.text("false")
    return [
        sa.Column("status", sa.String(32), nullable=False, server_default="POSTED"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_jurisdiction", sa.String(32), nullable=False, server_default="AE"),
        sa.Column("tax_policy_reference", sa.String(64), nullable=True),
        sa.Column("is_tax_recoverable", sa.Boolean(), nullable=False, server_default=false_default),
        sa.Column("payment_method", sa.String(32), nullable=False, server_default="BANK_TRANSFER"),
        sa.Column("document_reference", sa.String(255), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_by", sa.String(64), nullable=True),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
        sa.Column(
            "journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '3000ms';")

    for col in _expense_columns():
        op.add_column("expenses", col)

    op.create_index("ix_expenses_status", "expenses", ["status"])
    op.create_index("ix_expenses_journal_entry_id", "expenses", ["journal_entry_id"])

    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE expenses ADD CONSTRAINT chk_expense_maker_checker_sod "
            "CHECK ((status NOT IN ('APPROVED', 'POSTED')) OR created_by IS NULL OR approved_by IS NULL "
            "OR created_by != approved_by OR is_self_approved = TRUE) NOT VALID;"
        )
        op.execute("ALTER TABLE expenses VALIDATE CONSTRAINT chk_expense_maker_checker_sod;")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE expenses DROP CONSTRAINT IF EXISTS chk_expense_maker_checker_sod;")

    op.drop_index("ix_expenses_journal_entry_id", "expenses")
    op.drop_index("ix_expenses_status", "expenses")
    with op.batch_alter_table("expenses") as batch_op:
        for col in reversed(_expense_columns()):
            batch_op.drop_column(col.name)
