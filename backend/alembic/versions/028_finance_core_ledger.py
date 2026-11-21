"""Core Double-Entry General Ledger and Chart of Accounts (Phase 4A).

Revision ID: 028_finance_core_ledger
Revises: 027_product_unit_cost_nullable
Create Date: 2026-11-20

Creates foundational double-entry accounting tables:
- finance_accounts: Chart of Accounts with normal balance polarity and monetary flags
- finance_accounting_periods: Fiscal periods with open/closed posting locks
- finance_journal_entries: General Ledger headers with tamper-evident hash chaining
- finance_journal_lines: Balanced debit and credit posting lines
- finance_audit_events: Cryptographic audit log for financial events
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "028_finance_core_ledger"
down_revision: Union[str, None] = "027_product_unit_cost_nullable"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. finance_accounts
    op.create_table(
        "finance_accounts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("account_code", sa.String(32), nullable=False),
        sa.Column("account_name", sa.String(128), nullable=False),
        sa.Column("description", sa.String(255), nullable=True),
        sa.Column("account_type", sa.String(32), nullable=False),
        sa.Column("account_subtype", sa.String(64), nullable=False),
        sa.Column("normal_balance", sa.String(16), nullable=False),
        sa.Column("parent_account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_monetary", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "account_code", name="uq_finance_accounts_code_per_business"),
    )
    op.create_index("ix_finance_accounts_business_id", "finance_accounts", ["business_id"])
    op.create_index("ix_finance_accounts_account_code", "finance_accounts", ["account_code"])
    op.create_index("ix_finance_accounts_parent_id", "finance_accounts", ["parent_account_id"])
    op.create_index("ix_finance_accounts_biz_type", "finance_accounts", ["business_id", "account_type"])
    op.create_index("ix_finance_accounts_biz_code", "finance_accounts", ["business_id", "account_code"])

    # 2. finance_accounting_periods
    op.create_table(
        "finance_accounting_periods",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("period_code", sa.String(32), nullable=False),
        sa.Column("period_name", sa.String(64), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("is_closed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "period_code", name="uq_finance_periods_code_per_business"),
        sa.CheckConstraint("start_date <= end_date", name="chk_finance_period_date_range"),
    )
    op.create_index("ix_finance_periods_business_id", "finance_accounting_periods", ["business_id"])
    op.create_index("ix_finance_periods_period_code", "finance_accounting_periods", ["period_code"])
    op.create_index("ix_finance_periods_biz_dates", "finance_accounting_periods", ["business_id", "start_date", "end_date"])

    # 3. finance_journal_entries
    op.create_table(
        "finance_journal_entries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("entry_number", sa.String(64), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("accounting_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="MANUAL"),
        sa.Column("source_id", sa.String(128), nullable=True),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("memo", sa.String(1000), nullable=True),
        sa.Column("period_id", sa.String(36), sa.ForeignKey("finance_accounting_periods.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("posted_by", sa.String(64), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversal_of_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reversed_by_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("total_debit", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_credit", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("entry_hash", sa.String(64), nullable=True),
        sa.Column("prev_hash", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "entry_number", name="uq_finance_journal_entry_number"),
        sa.CheckConstraint("total_debit >= 0", name="chk_journal_total_debit_non_negative"),
        sa.CheckConstraint("total_credit >= 0", name="chk_journal_total_credit_non_negative"),
    )
    op.create_index("ix_finance_journal_business_id", "finance_journal_entries", ["business_id"])
    op.create_index("ix_finance_journal_entry_number", "finance_journal_entries", ["entry_number"])
    op.create_index("ix_finance_journal_biz_status", "finance_journal_entries", ["business_id", "status"])
    op.create_index("ix_finance_journal_biz_date", "finance_journal_entries", ["business_id", "accounting_date"])
    op.create_index("ix_finance_journal_source", "finance_journal_entries", ["business_id", "source_type", "source_id"])

    # 4. finance_journal_lines
    op.create_table(
        "finance_journal_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("debit_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("credit_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("description", sa.String(255), nullable=True),
        sa.Column("memo", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("journal_entry_id", "line_number", name="uq_finance_line_number_per_entry"),
        sa.CheckConstraint("debit_amount >= 0", name="chk_journal_line_debit_non_negative"),
        sa.CheckConstraint("credit_amount >= 0", name="chk_journal_line_credit_non_negative"),
        sa.CheckConstraint(
            "(debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)",
            name="chk_journal_line_polarity_exclusive",
        ),
    )
    op.create_index("ix_finance_lines_journal_id", "finance_journal_lines", ["journal_entry_id"])
    op.create_index("ix_finance_lines_business_id", "finance_journal_lines", ["business_id"])
    op.create_index("ix_finance_lines_account_id", "finance_journal_lines", ["account_id"])
    op.create_index("ix_finance_lines_biz_account", "finance_journal_lines", ["business_id", "account_id"])

    # 5. finance_audit_events
    op.create_table(
        "finance_audit_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("actor_role", sa.String(32), nullable=False, server_default="owner"),
        sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("event_category", sa.String(32), nullable=False),
        sa.Column("target_entity", sa.String(64), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=False),
        sa.Column("change_summary", sa.JSON(), nullable=False),
        sa.Column("rationale", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_audit_business_id", "finance_audit_events", ["business_id"])
    op.create_index("ix_finance_audit_biz_category", "finance_audit_events", ["business_id", "event_category"])
    op.create_index("ix_finance_audit_biz_timestamp", "finance_audit_events", ["business_id", "event_timestamp"])


def downgrade() -> None:
    op.drop_table("finance_audit_events")
    op.drop_table("finance_journal_lines")
    op.drop_table("finance_journal_entries")
    op.drop_table("finance_accounting_periods")
    op.drop_table("finance_accounts")
