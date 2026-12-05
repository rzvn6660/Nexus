"""Finance Brain R5: Opening Balances, Bank Reconciliation, Tax Policies & FX Foundations.

Revision ID: 040_finance_r5_essential_accounting
Revises: 039_finance_r2_cfo_decision_created_by
Create Date: 2026-12-03

Forward-only migration creating normalized accounting tables for:
- Opening balance batches and account-level lines (Maker/Checker + single-posting FK).
- Bank accounts, SHA-256 deduplicated statement imports, statement transactions, and reconciliation audit trail.
- Versioned tax policies by jurisdiction/effective dates.
- Explicit dated FX exchange rates and controlled period-end FX revaluation runs.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "040_finance_r5_essential_accounting"
down_revision: str | None = "039_finance_r2_cfo_decision_created_by"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '3000ms';")

    false_default = sa.text("false")
    true_default = sa.text("true")

    # 1. Opening Balances
    op.create_table(
        "finance_opening_balance_batches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column(
            "period_id",
            sa.String(36),
            sa.ForeignKey("finance_accounting_periods.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("opening_date", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("source_reference", sa.String(255), nullable=True),
        sa.Column("evidence_reference", sa.String(512), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("total_debits", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_credits", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("submitted_by", sa.String(64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_by", sa.String(64), nullable=True),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
        sa.Column("posted_by", sa.String(64), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="RESTRICT"),
            nullable=True,
            unique=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_finance_ob_batches_business_id", "finance_opening_balance_batches", ["business_id"])
    op.create_index("ix_ob_batches_biz_status", "finance_opening_balance_batches", ["business_id", "status"])

    op.create_table(
        "finance_opening_balance_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "batch_id",
            sa.String(36),
            sa.ForeignKey("finance_opening_balance_batches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column(
            "account_id",
            sa.String(36),
            sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("debit_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("credit_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("source_reference", sa.String(255), nullable=True),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(debit_amount >= 0 AND credit_amount >= 0) AND NOT (debit_amount > 0 AND credit_amount > 0)",
            name="chk_ob_line_single_sided_non_negative",
        ),
    )
    op.create_index("ix_finance_ob_lines_batch_id", "finance_opening_balance_lines", ["batch_id"])
    op.create_index("ix_finance_ob_lines_business_id", "finance_opening_balance_lines", ["business_id"])

    # 2. Bank Reconciliation
    op.create_table(
        "finance_bank_accounts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column(
            "gl_account_id",
            sa.String(36),
            sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("account_name", sa.String(128), nullable=False),
        sa.Column("bank_name", sa.String(128), nullable=False),
        sa.Column("account_number_last4", sa.String(8), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=true_default),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_fin_bank_accounts_biz_currency", "finance_bank_accounts", ["business_id", "currency"])

    op.create_table(
        "finance_bank_statement_imports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column(
            "bank_account_id",
            sa.String(36),
            sa.ForeignKey("finance_bank_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("file_format", sa.String(32), nullable=False, server_default="CSV"),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("statement_start_date", sa.Date(), nullable=True),
        sa.Column("statement_end_date", sa.Date(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("imported_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_skipped_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="COMPLETED"),
        sa.Column("imported_by", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "business_id",
            "bank_account_id",
            "file_sha256",
            name="uq_bank_statement_import_file_sha",
        ),
    )
    op.create_index("ix_bank_stmt_imports_biz", "finance_bank_statement_imports", ["business_id"])

    op.create_table(
        "finance_bank_statement_transactions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column(
            "bank_account_id",
            sa.String(36),
            sa.ForeignKey("finance_bank_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "statement_import_id",
            sa.String(36),
            sa.ForeignKey("finance_bank_statement_imports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("value_date", sa.Date(), nullable=True),
        sa.Column("reference", sa.String(128), nullable=True),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("running_balance", sa.Numeric(18, 4), nullable=True),
        sa.Column("transaction_fingerprint", sa.String(64), nullable=False),
        sa.Column("reconciliation_status", sa.String(32), nullable=False, server_default="UNMATCHED"),
        sa.Column(
            "matched_journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "matched_journal_line_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_lines.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("matched_by", sa.String(64), nullable=True),
        sa.Column("matched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("adjustment_type", sa.String(32), nullable=True),
        sa.Column(
            "adjustment_journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "bank_account_id",
            "transaction_fingerprint",
            name="uq_bank_stmt_txn_fingerprint",
        ),
    )
    op.create_index(
        "ix_bank_stmt_txn_biz_status_date",
        "finance_bank_statement_transactions",
        ["business_id", "reconciliation_status", "transaction_date"],
    )

    op.create_table(
        "finance_bank_reconciliation_audits",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column(
            "bank_transaction_id",
            sa.String(36),
            sa.ForeignKey("finance_bank_statement_transactions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("journal_entry_id", sa.String(36), nullable=True),
        sa.Column("journal_line_id", sa.String(36), nullable=True),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_bank_rec_audits_txn", "finance_bank_reconciliation_audits", ["bank_transaction_id"])

    # 3. Tax Policies & FX
    op.create_table(
        "finance_tax_policies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("policy_code", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("jurisdiction", sa.String(32), nullable=False),
        sa.Column("tax_type", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("rate", sa.Numeric(7, 6), nullable=False),
        sa.Column("is_inclusive", sa.Boolean(), nullable=False, server_default=false_default),
        sa.Column("is_exempt", sa.Boolean(), nullable=False, server_default=false_default),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("output_tax_account_code", sa.String(32), nullable=False, server_default="2210"),
        sa.Column("input_tax_account_code", sa.String(32), nullable=False, server_default="2220"),
        sa.Column("evidence_reference", sa.String(512), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=true_default),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "business_id", "policy_code", "version", name="uq_tax_policy_biz_code_version"
        ),
        sa.CheckConstraint("rate >= 0 AND rate <= 1", name="chk_tax_policy_rate_bounds"),
    )
    op.create_index(
        "ix_tax_policy_lookup",
        "finance_tax_policies",
        ["business_id", "jurisdiction", "tax_type", "effective_from"],
    )

    op.create_table(
        "finance_fx_rates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("from_currency", sa.String(3), nullable=False),
        sa.Column("to_currency", sa.String(3), nullable=False),
        sa.Column("rate", sa.Numeric(18, 8), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(128), nullable=False),
        sa.Column("source_reference", sa.String(512), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "business_id",
            "from_currency",
            "to_currency",
            "effective_date",
            "source",
            name="uq_fx_rate_biz_pair_date_source",
        ),
        sa.CheckConstraint("rate > 0", name="chk_fx_rate_positive"),
    )
    op.create_index(
        "ix_fx_rate_pair_date",
        "finance_fx_rates",
        ["business_id", "from_currency", "to_currency", "effective_date"],
    )

    op.create_table(
        "finance_fx_revaluation_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column(
            "period_id",
            sa.String(36),
            sa.ForeignKey("finance_accounting_periods.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("revaluation_date", sa.Date(), nullable=False),
        sa.Column("functional_currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("unrealized_gain_loss", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("details_json", sa.JSON(), nullable=False),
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
            unique=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_fx_reval_biz_status", "finance_fx_revaluation_runs", ["business_id", "status"])

    if bind.dialect.name == "postgresql":
        for table_name, cname, status_col in [
            ("finance_opening_balance_batches", "chk_opening_balance_maker_checker_sod", "status"),
            ("finance_fx_revaluation_runs", "chk_fx_revaluation_maker_checker_sod", "status"),
        ]:
            op.execute(
                f"ALTER TABLE {table_name} ADD CONSTRAINT {cname} "
                f"CHECK (({status_col} NOT IN ('APPROVED', 'POSTED')) OR created_by IS NULL "
                f"OR approved_by IS NULL OR created_by != approved_by OR is_self_approved = TRUE) NOT VALID;"
            )
            op.execute(f"ALTER TABLE {table_name} VALIDATE CONSTRAINT {cname};")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '3000ms';")
        op.execute(
            "ALTER TABLE finance_fx_revaluation_runs DROP CONSTRAINT IF EXISTS chk_fx_revaluation_maker_checker_sod;"
        )
        op.execute(
            "ALTER TABLE finance_opening_balance_batches DROP CONSTRAINT IF EXISTS chk_opening_balance_maker_checker_sod;"
        )

    op.drop_table("finance_fx_revaluation_runs")
    op.drop_table("finance_fx_rates")
    op.drop_table("finance_tax_policies")
    op.drop_table("finance_bank_reconciliation_audits")
    op.drop_table("finance_bank_statement_transactions")
    op.drop_table("finance_bank_statement_imports")
    op.drop_table("finance_bank_accounts")
    op.drop_table("finance_opening_balance_lines")
    op.drop_table("finance_opening_balance_batches")
