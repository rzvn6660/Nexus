"""Workstream 1: OD-001 Signed Tax Policy Keys, OD-002 FX T+1 Reversal, and Accruals/Prepayments.

Revision ID: 041_finance_ws1_fx_tax_accruals
Revises: 040_finance_r5_essential_accounting
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "041_finance_ws1_fx_tax_accruals"
down_revision: str | None = "040_finance_r5_essential_accounting"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '3000ms';")

    false_default = sa.text("false")

    # 1. OD-001 Tax Policy package metadata & signing keys
    op.add_column("finance_tax_policies", sa.Column("gazette_reference", sa.String(256), nullable=True))
    op.add_column("finance_tax_policies", sa.Column("signature_hex", sa.String(256), nullable=True))
    op.add_column("finance_tax_policies", sa.Column("key_id", sa.String(64), nullable=True))
    op.add_column("finance_tax_policies", sa.Column("package_hash", sa.String(64), nullable=True))
    op.add_column("finance_tax_policies", sa.Column("superseded_by_id", sa.String(36), nullable=True))

    op.create_table(
        "finance_tax_signing_keys",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("key_id", sa.String(64), nullable=False),
        sa.Column("algorithm", sa.String(32), nullable=False, server_default="ed25519"),
        sa.Column("public_key_pem", sa.String(1024), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.String(64), nullable=True),
        sa.Column("revocation_reason", sa.String(500), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("business_id", "key_id", name="uq_tax_signing_key_biz_key_id"),
    )
    op.create_index("ix_finance_tax_signing_keys_business_id", "finance_tax_signing_keys", ["business_id"])
    op.create_index("ix_finance_tax_signing_keys_status", "finance_tax_signing_keys", ["status"])

    # 2. OD-002 FX Revaluation T+1 Reversal tracking
    op.add_column("finance_fx_revaluation_runs", sa.Column("reversal_date", sa.Date(), nullable=True))
    op.add_column(
        "finance_fx_revaluation_runs",
        sa.Column(
            "reversal_journal_entry_id",
            sa.String(36),
            sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
    )

    # 3. Accruals & Prepayments Schedules
    op.create_table(
        "finance_accrual_schedules",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("schedule_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("recognized_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("periods_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("pl_account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("bs_account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("evidence_reference", sa.String(512), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("total_amount > 0", name="chk_accrual_sched_positive_amt"),
        sa.CheckConstraint("periods_count >= 1", name="chk_accrual_sched_periods_min"),
    )
    op.create_index("ix_finance_accrual_schedules_business_id", "finance_accrual_schedules", ["business_id"])
    op.create_index("ix_finance_accrual_schedules_status", "finance_accrual_schedules", ["status"])

    op.create_table(
        "finance_accrual_schedule_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "schedule_id",
            sa.String(36),
            sa.ForeignKey("finance_accrual_schedules.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("period_number", sa.Integer(), nullable=False),
        sa.Column("recognition_date", sa.Date(), nullable=False),
        sa.Column("reversal_date", sa.Date(), nullable=True),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True, unique=True),
        sa.Column("reversal_journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("schedule_id", "period_number", name="uq_accrual_line_sched_period"),
        sa.CheckConstraint("amount > 0", name="chk_accrual_line_positive_amt"),
    )
    op.create_index("ix_finance_accrual_schedule_lines_schedule_id", "finance_accrual_schedule_lines", ["schedule_id"])
    op.create_index("ix_finance_accrual_schedule_lines_business_id", "finance_accrual_schedule_lines", ["business_id"])
    op.create_index("ix_finance_accrual_schedule_lines_recognition_date", "finance_accrual_schedule_lines", ["recognition_date"])
    op.create_index("ix_finance_accrual_schedule_lines_status", "finance_accrual_schedule_lines", ["status"])


def downgrade() -> None:
    op.drop_table("finance_accrual_schedule_lines")
    op.drop_table("finance_accrual_schedules")
    op.drop_column("finance_fx_revaluation_runs", "reversal_journal_entry_id")
    op.drop_column("finance_fx_revaluation_runs", "reversal_date")
    op.drop_table("finance_tax_signing_keys")
    op.drop_column("finance_tax_policies", "superseded_by_id")
    op.drop_column("finance_tax_policies", "package_hash")
    op.drop_column("finance_tax_policies", "key_id")
    op.drop_column("finance_tax_policies", "signature_hex")
    op.drop_column("finance_tax_policies", "gazette_reference")
