"""WP-16: Complete Finance Operations (Credit Note Allocations, Customer Advances, Vendor Prepayments, Bank Recon Sessions & Multi-Matches).

Revision ID: 043_wp16_finance_operations
Revises: 042_commercial_and_purchasing_workflows
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "043_wp16_finance_operations"
down_revision: str | None = "042_commercial_and_purchasing_workflows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '3000ms';")

    op.create_table(
        "finance_credit_note_allocations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "credit_note_id",
            sa.String(36),
            sa.ForeignKey("finance_credit_notes.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "invoice_id",
            sa.String(36),
            sa.ForeignKey("finance_invoices.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("allocated_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("allocation_date", sa.Date(), nullable=False),
        sa.Column("allocated_by", sa.String(64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_fin_cn_alloc_biz_cn", "finance_credit_note_allocations", ["business_id", "credit_note_id"])
    op.create_index("ix_fin_cn_alloc_biz_inv", "finance_credit_note_allocations", ["business_id", "invoice_id"])

    op.create_table(
        "finance_customer_advances",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "customer_id",
            sa.Integer(),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("advance_number", sa.String(64), nullable=False),
        sa.Column("receipt_date", sa.Date(), nullable=False, index=True),
        sa.Column("payment_method", sa.String(32), nullable=False, server_default="BANK_TRANSFER"),
        sa.Column(
            "bank_account_id",
            sa.String(36),
            sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("applied_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("refunded_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT", index=True),
        sa.Column("reference", sa.String(128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "refund_journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("business_id", "advance_number", name="uq_fin_cust_advance_biz_num"),
    )
    op.create_index("ix_fin_cust_adv_biz_cust_status", "finance_customer_advances", ["business_id", "customer_id", "status"])

    op.create_table(
        "finance_customer_advance_allocations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "customer_advance_id",
            sa.String(36),
            sa.ForeignKey("finance_customer_advances.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "invoice_id",
            sa.String(36),
            sa.ForeignKey("finance_invoices.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("allocated_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("allocation_date", sa.Date(), nullable=False),
        sa.Column(
            "journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("allocated_by", sa.String(64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "finance_vendor_prepayments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "supplier_id",
            sa.String(36),
            sa.ForeignKey("finance_suppliers.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("prepayment_number", sa.String(64), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False, index=True),
        sa.Column("payment_method", sa.String(32), nullable=False, server_default="BANK_TRANSFER"),
        sa.Column(
            "bank_account_id",
            sa.String(36),
            sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("applied_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("refunded_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT", index=True),
        sa.Column("reference", sa.String(128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "refund_journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("business_id", "prepayment_number", name="uq_fin_vendor_prepay_biz_num"),
    )
    op.create_index("ix_fin_vendor_prepay_biz_sup_status", "finance_vendor_prepayments", ["business_id", "supplier_id", "status"])

    op.create_table(
        "finance_vendor_prepayment_allocations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "vendor_prepayment_id",
            sa.String(36),
            sa.ForeignKey("finance_vendor_prepayments.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "bill_id",
            sa.String(36),
            sa.ForeignKey("finance_vendor_bills.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("allocated_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("allocation_date", sa.Date(), nullable=False),
        sa.Column(
            "journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("allocated_by", sa.String(64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "finance_bank_statement_matches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "bank_transaction_id",
            sa.String(36),
            sa.ForeignKey("finance_bank_statement_transactions.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "journal_line_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_lines.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("matched_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("matched_by", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("business_id", "journal_line_id", name="uq_bank_stmt_match_biz_jline"),
    )

    op.create_table(
        "finance_bank_reconciliation_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "bank_account_id",
            sa.String(36),
            sa.ForeignKey("finance_bank_accounts.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("statement_start_date", sa.Date(), nullable=False),
        sa.Column("statement_end_date", sa.Date(), nullable=False),
        sa.Column("opening_balance", sa.Numeric(18, 4), nullable=False),
        sa.Column("closing_balance", sa.Numeric(18, 4), nullable=False),
        sa.Column("gl_book_balance", sa.Numeric(18, 4), nullable=False),
        sa.Column("unreconciled_difference", sa.Numeric(18, 4), nullable=False),
        sa.Column("matched_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unmatched_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT", index=True),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("submitted_by", sa.String(64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_fin_bank_recon_sess_biz_acct_dates",
        "finance_bank_reconciliation_sessions",
        ["business_id", "bank_account_id", "statement_start_date", "statement_end_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_fin_bank_recon_sess_biz_acct_dates", table_name="finance_bank_reconciliation_sessions")
    op.drop_table("finance_bank_reconciliation_sessions")
    op.drop_table("finance_bank_statement_matches")
    op.drop_table("finance_vendor_prepayment_allocations")
    op.drop_index("ix_fin_vendor_prepay_biz_sup_status", table_name="finance_vendor_prepayments")
    op.drop_table("finance_vendor_prepayments")
    op.drop_table("finance_customer_advance_allocations")
    op.drop_index("ix_fin_cust_adv_biz_cust_status", table_name="finance_customer_advances")
    op.drop_table("finance_customer_advances")
    op.drop_index("ix_fin_cn_alloc_biz_inv", table_name="finance_credit_note_allocations")
    op.drop_index("ix_fin_cn_alloc_biz_cn", table_name="finance_credit_note_allocations")
    op.drop_table("finance_credit_note_allocations")
