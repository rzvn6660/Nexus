"""General Ledger Journal Entry and Journal Line ORM models for NEXUS Finance Brain (Phase 4A).

Implements canonical double-entry recording, lifecycle state management
(DRAFT -> VALIDATED -> POSTED -> REVERSED), tamper-evident cryptographic chaining,
and exact fixed-point decimal arithmetic (NUMERIC(18, 4)).
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import List, Optional, TYPE_CHECKING
from uuid import uuid4
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    DDL,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.finance.account import Account
    from app.models.finance.period import AccountingPeriod


class JournalEntryStatus(str, Enum):
    """Enforced lifecycle states for a General Ledger voucher."""
    DRAFT = "DRAFT"              # Editable workspace; excluded from authoritative balances
    VALIDATED = "VALIDATED"      # Pre-flight checked; debits equal credits; pending posting
    POSTED = "POSTED"            # Committed financial truth; immutable; contributes to GL balances
    REVERSED = "REVERSED"        # Compensated by an equal-and-opposite reversal voucher


class JournalSourceType(str, Enum):
    """Provenance classifier for journal vouchers."""
    MANUAL = "MANUAL"
    POS_SALE = "POS_SALE"
    POS_REFUND = "POS_REFUND"
    EXPENSE = "EXPENSE"
    OPENING_BALANCE = "OPENING_BALANCE"
    BANK_ADJUSTMENT = "BANK_ADJUSTMENT"
    FX_REVALUATION = "FX_REVALUATION"
    ACCRUAL = "ACCRUAL"
    PREPAYMENT = "PREPAYMENT"
    REVERSAL = "REVERSAL"
    PERIOD_CLOSE = "PERIOD_CLOSE"
    LOAN_DISBURSEMENT = "LOAN_DISBURSEMENT"
    LOAN_REPAYMENT = "LOAN_REPAYMENT"
    LOAN_INTEREST = "LOAN_INTEREST"
    EQUITY_TRANSACTION = "EQUITY_TRANSACTION"


class JournalEntry(Base, TimestampMixin):
    """
    General Ledger Journal Entry (Header).
    
    Represents an atomic, balanced financial transaction consisting of two or more
    journal lines. Once POSTED, the entry cannot be updated or deleted; it can
    only be compensated via a linked REVERSED / REVERSAL transaction.
    """
    __tablename__ = "finance_journal_entries"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business workspace ownership"
    )
    entry_number: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="Voucher reference e.g. JV-2026-00001"
    )
    entry_date: Mapped[date] = mapped_column(
        Date, index=True, nullable=False, doc="Commercial / transaction date"
    )
    accounting_date: Mapped[date] = mapped_column(
        Date, index=True, nullable=False, doc="Effective posting date in general ledger"
    )
    status: Mapped[str] = mapped_column(
        String(32), index=True, default=JournalEntryStatus.DRAFT.value, nullable=False
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="AED", nullable=False, doc="Functional currency ISO code"
    )
    source_type: Mapped[str] = mapped_column(
        String(32), index=True, default=JournalSourceType.MANUAL.value, nullable=False
    )
    source_id: Mapped[Optional[str]] = mapped_column(
        String(128), index=True, nullable=True, doc="Upstream operational ID (e.g. sale.id) for idempotency"
    )
    description: Mapped[str] = mapped_column(
        String(500), nullable=False, doc="Business explanation of the transaction"
    )
    memo: Mapped[Optional[str]] = mapped_column(
        String(1000), nullable=True, doc="Internal notes, documentary references, or justifications"
    )
    period_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_accounting_periods.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        doc="Fiscal accounting period linked to this entry",
    )
    created_by: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="User ID who created the draft"
    )
    posted_by: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="User ID who authorized posting"
    )
    posted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, doc="Timestamp when voucher became POSTED"
    )
    reversal_of_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        doc="If this is a REVERSAL entry, references the original entry being reversed",
    )
    reversed_by_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        doc="If this entry has been REVERSED, references the compensating reversal entry",
    )
    total_debit: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False, doc="Sum of debit lines"
    )
    total_credit: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False, doc="Sum of credit lines"
    )
    entry_hash: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="RFC 8785 canonical SHA-256 hash of this entry"
    )
    prev_hash: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="SHA-256 hash of preceding posted entry (tamper-evident chain)"
    )
    chain_sequence: Mapped[Optional[int]] = mapped_column(
        BigInteger, nullable=True, doc="Monotonic per-business sequence number for posted entries"
    )
    hash_version: Mapped[int] = mapped_column(
        SmallInteger, default=1, server_default="1", nullable=False, doc="Hash specification version (1=legacy, 2=R1 RFC 8785)"
    )
    signature_hex: Mapped[Optional[str]] = mapped_column(
        String(128), nullable=True, doc="HMAC-SHA256 or Ed25519 signature over entry_hash"
    )
    signature_key_id: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="Key identifier used to sign entry_hash"
    )
    signature_algorithm: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True, doc="Signature algorithm identifier (e.g. hmac-sha256, ed25519)"
    )
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False, doc="True if posted under sole-proprietor/system/emergency exception"
    )

    # Relationships
    lines: Mapped[List["JournalLine"]] = relationship(
        "JournalLine",
        back_populates="journal_entry",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="JournalLine.line_number",
    )
    period: Mapped[Optional["AccountingPeriod"]] = relationship(
        "AccountingPeriod", foreign_keys=[period_id]
    )
    reversal_of: Mapped[Optional["JournalEntry"]] = relationship(
        "JournalEntry",
        remote_side=[id],
        foreign_keys=[reversal_of_id],
        post_update=True,
    )
    reversed_by: Mapped[Optional["JournalEntry"]] = relationship(
        "JournalEntry",
        remote_side=[id],
        foreign_keys=[reversed_by_id],
        post_update=True,
    )

    __table_args__ = (
        UniqueConstraint("business_id", "entry_number", name="uq_finance_journal_entry_number"),
        Index("ix_finance_journal_biz_status", "business_id", "status"),
        Index("ix_finance_journal_biz_date", "business_id", "accounting_date"),
        Index(
            "uq_finance_journal_source",
            "business_id",
            "source_type",
            "source_id",
            unique=True,
            postgresql_where=text("source_id IS NOT NULL"),
            sqlite_where=text("source_id IS NOT NULL"),
        ),
        CheckConstraint("total_debit >= 0", name="chk_journal_total_debit_non_negative"),
        CheckConstraint("total_credit >= 0", name="chk_journal_total_credit_non_negative"),
        CheckConstraint(
            "(status NOT IN ('POSTED', 'REVERSED')) OR (total_debit = total_credit AND total_debit > 0)",
            name="chk_journal_posted_balance_equality",
        ),
    )

    @property
    def tenant_id(self) -> str:
        return self.business_id

    @property
    def is_balanced(self) -> bool:
        """Check if sum of functional debits exactly equals functional credits."""
        return self.total_debit == self.total_credit and self.total_debit > Decimal("0.0000")

    def recompute_totals(self) -> None:
        """Deterministically sum debit and credit line amounts using exact Decimals."""
        deb = Decimal("0.0000")
        cred = Decimal("0.0000")
        for line in self.lines:
            deb += line.debit_amount
            cred += line.credit_amount
        self.total_debit = deb
        self.total_credit = cred

    def __repr__(self) -> str:
        return f"<JournalEntry({self.entry_number}, {self.accounting_date}, status={self.status}, Dr={self.total_debit}, Cr={self.total_credit})>"


class JournalLine(Base, TimestampMixin):
    """
    Individual debit or credit posting line within a Journal Entry.
    """
    __tablename__ = "finance_journal_lines"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    journal_entry_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business workspace ownership"
    )
    account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    line_number: Mapped[int] = mapped_column(
        Integer, nullable=False, doc="1-based sequence order within voucher"
    )
    debit_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False, doc="Debit amount in functional currency"
    )
    credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False, doc="Credit amount in functional currency"
    )
    description: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, doc="Line item description / narrative"
    )
    memo: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True, doc="Supplementary line metadata or document reference"
    )

    # Relationships
    journal_entry: Mapped["JournalEntry"] = relationship("JournalEntry", back_populates="lines")
    account: Mapped["Account"] = relationship("Account", lazy="joined")

    __table_args__ = (
        UniqueConstraint("journal_entry_id", "line_number", name="uq_finance_line_number_per_entry"),
        Index("ix_finance_lines_biz_account", "business_id", "account_id"),
        CheckConstraint("debit_amount >= 0", name="chk_journal_line_debit_non_negative"),
        CheckConstraint("credit_amount >= 0", name="chk_journal_line_credit_non_negative"),
        CheckConstraint(
            "(debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)",
            name="chk_journal_line_polarity_exclusive",
        ),
    )

    @property
    def tenant_id(self) -> str:
        return self.business_id

    def __repr__(self) -> str:
        return f"<JournalLine(entry={self.journal_entry_id}, line={self.line_number}, Dr={self.debit_amount}, Cr={self.credit_amount})>"


# ------------------------------------------------------------------------------
# SQLite Triggers for In-Memory Test Environments (DDL Event Listeners)
# ------------------------------------------------------------------------------
# In PostgreSQL, migrations 029 and 030 create server-side PL/pgSQL triggers.
# For SQLite environments (such as in-memory test suites where migrations are not run),
# this DDL listener ensures direct SQL INSERT immutability enforcement.

_sqlite_trigger_insert_line = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS trg_sqlite_prevent_posted_line_insert
    BEFORE INSERT ON finance_journal_lines
    FOR EACH ROW
    WHEN (SELECT status FROM finance_journal_entries WHERE id = NEW.journal_entry_id) IN ('POSTED', 'REVERSED')
    BEGIN
        SELECT RAISE(FAIL, 'Cannot insert lines into a POSTED or REVERSED journal entry');
    END;
    """
)
event.listen(JournalLine.__table__, "after_create", _sqlite_trigger_insert_line.execute_if(dialect="sqlite"))


