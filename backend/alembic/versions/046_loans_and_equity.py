"""WP-40: Loans, debt amortization schedules, equity stakeholders, and equity transactions.

Revision ID: 046_loans_and_equity
Revises: 045_organization_invitations
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

revision = "046_loans_and_equity"
down_revision = "045_organization_invitations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "finance_loan_facilities",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "business_id",
            sa.String(length=36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("facility_code", sa.String(length=64), nullable=False),
        sa.Column("lender_name", sa.String(length=255), nullable=False),
        sa.Column("loan_type", sa.String(length=32), nullable=False, server_default="TERM_LOAN"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("principal_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column(
            "outstanding_principal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"
        ),
        sa.Column("annual_interest_rate", sa.Numeric(10, 6), nullable=False),
        sa.Column("term_months", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("maturity_date", sa.Date(), nullable=False),
        sa.Column(
            "repayment_frequency", sa.String(length=16), nullable=False, server_default="MONTHLY"
        ),
        sa.Column(
            "amortization_method",
            sa.String(length=24),
            nullable=False,
            server_default="EQUAL_PAYMENT",
        ),
        sa.Column(
            "liability_account_id",
            sa.String(length=36),
            sa.ForeignKey("finance_accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "interest_expense_account_id",
            sa.String(length=36),
            sa.ForeignKey("finance_accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "cash_account_id",
            sa.String(length=36),
            sa.ForeignKey("finance_accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="DRAFT"),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("submitted_by", sa.String(length=64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("business_id", "facility_code", name="uq_loan_facility_biz_code"),
        sa.CheckConstraint("principal_amount > 0", name="chk_loan_principal_positive"),
        sa.CheckConstraint("outstanding_principal >= 0", name="chk_loan_outstanding_non_negative"),
        sa.CheckConstraint(
            "annual_interest_rate >= 0 AND annual_interest_rate <= 1", name="chk_loan_rate_bounds"
        ),
        sa.CheckConstraint("term_months > 0", name="chk_loan_term_positive"),
        sa.CheckConstraint("maturity_date >= start_date", name="chk_loan_maturity_after_start"),
    )
    op.create_index("ix_finance_loan_facilities_organization_id", "finance_loan_facilities", ["organization_id"])
    op.create_index("ix_finance_loan_facilities_business_id", "finance_loan_facilities", ["business_id"])
    op.create_index("ix_finance_loan_facilities_facility_code", "finance_loan_facilities", ["facility_code"])
    op.create_index("ix_finance_loan_facilities_start_date", "finance_loan_facilities", ["start_date"])
    op.create_index("ix_finance_loan_facilities_maturity_date", "finance_loan_facilities", ["maturity_date"])
    op.create_index("ix_finance_loan_facilities_status", "finance_loan_facilities", ["status"])
    op.create_index("ix_finance_loan_facilities_liability_account_id", "finance_loan_facilities", ["liability_account_id"])
    op.create_index("ix_finance_loan_facilities_interest_expense_account_id", "finance_loan_facilities", ["interest_expense_account_id"])
    op.create_index("ix_finance_loan_facilities_cash_account_id", "finance_loan_facilities", ["cash_account_id"])
    op.create_index("ix_loan_facilities_biz_status", "finance_loan_facilities", ["business_id", "status"])
    op.create_index("ix_loan_facilities_org_biz", "finance_loan_facilities", ["organization_id", "business_id"])

    op.create_table(
        "finance_loan_schedule_lines",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "business_id",
            sa.String(length=36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "loan_id",
            sa.String(length=36),
            sa.ForeignKey("finance_loan_facilities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("installment_number", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("opening_balance", sa.Numeric(18, 4), nullable=False),
        sa.Column("principal_due", sa.Numeric(18, 4), nullable=False),
        sa.Column("interest_due", sa.Numeric(18, 4), nullable=False),
        sa.Column("total_due", sa.Numeric(18, 4), nullable=False),
        sa.Column("closing_balance", sa.Numeric(18, 4), nullable=False),
        sa.Column("paid_principal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("paid_interest", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="SCHEDULED"),
        sa.Column(
            "journal_entry_id",
            sa.String(length=36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("loan_id", "installment_number", name="uq_loan_schedule_installment"),
        sa.CheckConstraint("installment_number > 0", name="chk_loan_sched_inst_positive"),
        sa.CheckConstraint("opening_balance >= 0", name="chk_loan_sched_open_non_neg"),
        sa.CheckConstraint("principal_due >= 0", name="chk_loan_sched_prin_non_neg"),
        sa.CheckConstraint("interest_due >= 0", name="chk_loan_sched_int_non_neg"),
        sa.CheckConstraint("total_due >= 0", name="chk_loan_sched_total_non_neg"),
        sa.CheckConstraint("closing_balance >= 0", name="chk_loan_sched_close_non_neg"),
        sa.CheckConstraint("paid_principal >= 0", name="chk_loan_sched_paid_prin_non_neg"),
        sa.CheckConstraint("paid_interest >= 0", name="chk_loan_sched_paid_int_non_neg"),
    )
    op.create_index("ix_finance_loan_schedule_lines_organization_id", "finance_loan_schedule_lines", ["organization_id"])
    op.create_index("ix_finance_loan_schedule_lines_business_id", "finance_loan_schedule_lines", ["business_id"])
    op.create_index("ix_finance_loan_schedule_lines_loan_id", "finance_loan_schedule_lines", ["loan_id"])
    op.create_index("ix_finance_loan_schedule_lines_due_date", "finance_loan_schedule_lines", ["due_date"])
    op.create_index("ix_finance_loan_schedule_lines_status", "finance_loan_schedule_lines", ["status"])
    op.create_index("ix_finance_loan_schedule_lines_journal_entry_id", "finance_loan_schedule_lines", ["journal_entry_id"])
    op.create_index("ix_loan_sched_biz_due_status", "finance_loan_schedule_lines", ["business_id", "due_date", "status"])

    op.create_table(
        "finance_loan_transactions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "business_id",
            sa.String(length=36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "loan_id",
            sa.String(length=36),
            sa.ForeignKey("finance_loan_facilities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "schedule_line_id",
            sa.String(length=36),
            sa.ForeignKey("finance_loan_schedule_lines.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("tx_type", sa.String(length=24), nullable=False),
        sa.Column("tx_date", sa.Date(), nullable=False),
        sa.Column("principal_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("interest_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("reference", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="DRAFT"),
        sa.Column(
            "journal_entry_id",
            sa.String(length=36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_by", sa.String(length=64), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("principal_amount >= 0", name="chk_loan_tx_prin_non_neg"),
        sa.CheckConstraint("interest_amount >= 0", name="chk_loan_tx_int_non_neg"),
        sa.CheckConstraint("total_amount > 0", name="chk_loan_tx_total_positive"),
    )
    op.create_index("ix_finance_loan_transactions_organization_id", "finance_loan_transactions", ["organization_id"])
    op.create_index("ix_finance_loan_transactions_business_id", "finance_loan_transactions", ["business_id"])
    op.create_index("ix_finance_loan_transactions_loan_id", "finance_loan_transactions", ["loan_id"])
    op.create_index("ix_finance_loan_transactions_schedule_line_id", "finance_loan_transactions", ["schedule_line_id"])
    op.create_index("ix_finance_loan_transactions_tx_type", "finance_loan_transactions", ["tx_type"])
    op.create_index("ix_finance_loan_transactions_tx_date", "finance_loan_transactions", ["tx_date"])
    op.create_index("ix_finance_loan_transactions_status", "finance_loan_transactions", ["status"])
    op.create_index("ix_finance_loan_transactions_journal_entry_id", "finance_loan_transactions", ["journal_entry_id"])
    op.create_index("ix_loan_tx_biz_status_date", "finance_loan_transactions", ["business_id", "status", "tx_date"])

    op.create_table(
        "finance_equity_stakeholders",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "business_id",
            sa.String(length=36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stakeholder_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("stakeholder_type", sa.String(length=24), nullable=False, server_default="FOUNDER"),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("share_class", sa.String(length=64), nullable=False, server_default="ORDINARY"),
        sa.Column("shares_held", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("capital_contributed", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("business_id", "stakeholder_code", name="uq_equity_stakeholder_biz_code"),
        sa.CheckConstraint("shares_held >= 0", name="chk_equity_shares_non_neg"),
        sa.CheckConstraint("capital_contributed >= 0", name="chk_equity_capital_non_neg"),
    )
    op.create_index("ix_finance_equity_stakeholders_organization_id", "finance_equity_stakeholders", ["organization_id"])
    op.create_index("ix_finance_equity_stakeholders_business_id", "finance_equity_stakeholders", ["business_id"])
    op.create_index("ix_finance_equity_stakeholders_stakeholder_code", "finance_equity_stakeholders", ["stakeholder_code"])
    op.create_index("ix_equity_stakeholders_biz_active", "finance_equity_stakeholders", ["business_id", "is_active"])
    op.create_index("ix_equity_stakeholders_org_biz", "finance_equity_stakeholders", ["organization_id", "business_id"])

    op.create_table(
        "finance_equity_transactions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "business_id",
            sa.String(length=36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "stakeholder_id",
            sa.String(length=36),
            sa.ForeignKey("finance_equity_stakeholders.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "counterparty_stakeholder_id",
            sa.String(length=36),
            sa.ForeignKey("finance_equity_stakeholders.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("tx_type", sa.String(length=32), nullable=False),
        sa.Column("tx_date", sa.Date(), nullable=False),
        sa.Column("share_count", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("price_per_share", sa.Numeric(18, 4), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("reference", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="DRAFT"),
        sa.Column(
            "equity_account_id",
            sa.String(length=36),
            sa.ForeignKey("finance_accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "cash_account_id",
            sa.String(length=36),
            sa.ForeignKey("finance_accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "journal_entry_id",
            sa.String(length=36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_by", sa.String(length=64), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("share_count >= 0", name="chk_equity_tx_shares_non_neg"),
        sa.CheckConstraint("amount >= 0", name="chk_equity_tx_amount_non_neg"),
        sa.CheckConstraint(
            "price_per_share IS NULL OR price_per_share >= 0", name="chk_equity_tx_pps_non_neg"
        ),
    )
    op.create_index("ix_finance_equity_transactions_organization_id", "finance_equity_transactions", ["organization_id"])
    op.create_index("ix_finance_equity_transactions_business_id", "finance_equity_transactions", ["business_id"])
    op.create_index("ix_finance_equity_transactions_stakeholder_id", "finance_equity_transactions", ["stakeholder_id"])
    op.create_index("ix_finance_equity_transactions_counterparty_stakeholder_id", "finance_equity_transactions", ["counterparty_stakeholder_id"])
    op.create_index("ix_finance_equity_transactions_tx_type", "finance_equity_transactions", ["tx_type"])
    op.create_index("ix_finance_equity_transactions_tx_date", "finance_equity_transactions", ["tx_date"])
    op.create_index("ix_finance_equity_transactions_status", "finance_equity_transactions", ["status"])
    op.create_index("ix_finance_equity_transactions_equity_account_id", "finance_equity_transactions", ["equity_account_id"])
    op.create_index("ix_finance_equity_transactions_cash_account_id", "finance_equity_transactions", ["cash_account_id"])
    op.create_index("ix_finance_equity_transactions_journal_entry_id", "finance_equity_transactions", ["journal_entry_id"])
    op.create_index("ix_equity_tx_biz_status_date", "finance_equity_transactions", ["business_id", "status", "tx_date"])


def downgrade() -> None:
    op.drop_table("finance_equity_transactions")
    op.drop_table("finance_equity_stakeholders")
    op.drop_table("finance_loan_transactions")
    op.drop_table("finance_loan_schedule_lines")
    op.drop_table("finance_loan_facilities")
