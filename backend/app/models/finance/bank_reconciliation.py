"""Bank Accounts, Statement Imports & Reconciliation ORM models (R5)."""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.finance.account import Account


class BankReconciliationStatus(str, Enum):
    """Lifecycle states for imported bank statement lines."""

    UNMATCHED = "UNMATCHED"
    MATCHED = "MATCHED"
    ADJUSTMENT_DRAFTED = "ADJUSTMENT_DRAFTED"
    ADJUSTMENT_POSTED = "ADJUSTMENT_POSTED"
    EXCLUDED = "EXCLUDED"


class FinanceBankAccount(Base, TimestampMixin):
    """Tenant bank account linked to a cash/bank GL account with explicit currency."""

    __tablename__ = "finance_bank_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    gl_account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    account_name: Mapped[str] = mapped_column(String(128), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(128), nullable=False)
    account_number_last4: Mapped[str | None] = mapped_column(String(8), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    gl_account: Mapped["Account"] = relationship("Account")

    __table_args__ = (
        Index("ix_fin_bank_accounts_biz_currency", "business_id", "currency"),
    )


class BankStatementImport(Base, TimestampMixin):
    """Immutable import log preserving file SHA-256 and statement import telemetry."""

    __tablename__ = "finance_bank_statement_imports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    bank_account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_bank_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(32), default="CSV", nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    statement_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    statement_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imported_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_skipped_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="COMPLETED", nullable=False)
    imported_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "bank_account_id",
            "file_sha256",
            name="uq_bank_statement_import_file_sha",
        ),
    )


class BankStatementTransaction(Base, TimestampMixin):
    """Individual bank statement line with fingerprint dedup and ledger reconciliation state."""

    __tablename__ = "finance_bank_statement_transactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    bank_account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_bank_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    statement_import_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_bank_statement_imports.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    transaction_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    value_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    running_balance: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    transaction_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    reconciliation_status: Mapped[str] = mapped_column(
        String(32),
        default=BankReconciliationStatus.UNMATCHED.value,
        index=True,
        nullable=False,
    )
    matched_journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    matched_journal_line_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_lines.id", ondelete="SET NULL"),
        nullable=True,
    )
    matched_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    adjustment_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    adjustment_journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "bank_account_id",
            "transaction_fingerprint",
            name="uq_bank_stmt_txn_fingerprint",
        ),
        Index(
            "ix_bank_stmt_txn_biz_status_date",
            "business_id",
            "reconciliation_status",
            "transaction_date",
        ),
    )


class BankReconciliationAudit(Base, TimestampMixin):
    """Append-only audit log of bank match, unmatch, and adjustment actions."""

    __tablename__ = "finance_bank_reconciliation_audits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    bank_transaction_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_bank_statement_transactions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    journal_entry_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    journal_line_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class BankReconciliationSessionStatus(str, Enum):
    """Lifecycle states for bank statement reconciliation close sessions."""

    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class BankStatementMatch(Base, TimestampMixin):
    """Supports multi-line / split matching between a bank statement line and GL lines."""

    __tablename__ = "finance_bank_statement_matches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    bank_transaction_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_bank_statement_transactions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    journal_entry_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    journal_line_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_journal_lines.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    matched_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    matched_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "journal_line_id",
            name="uq_bank_stmt_match_biz_jline",
        ),
    )


class BankReconciliationSession(Base, TimestampMixin):
    """Period-end bank reconciliation close & Maker/Checker sign-off record."""

    __tablename__ = "finance_bank_reconciliation_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    bank_account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_bank_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    statement_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    statement_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    closing_balance: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    gl_book_balance: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unreconciled_difference: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    matched_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unmatched_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        default=BankReconciliationSessionStatus.DRAFT.value,
        index=True,
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index(
            "ix_fin_bank_recon_sess_biz_acct_dates",
            "business_id",
            "bank_account_id",
            "statement_start_date",
            "statement_end_date",
        ),
    )
