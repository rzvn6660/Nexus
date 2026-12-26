"""Loans, Debt Amortization, and Equity / Cap-Table ORM models for NEXUS Finance Brain (WP-40).

Implements universal multi-tenant debt facilities, deterministic amortization schedules,
loan transactions (disbursements, repayments, prepayments, interest accruals),
equity stakeholders (cap table), and equity transactions (contributions, issuances,
dividends, transfers, withdrawals) with exact NUMERIC(18, 4) arithmetic and
Maker/Checker approval controls.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.finance.account import Account
    from app.models.finance.journal import JournalEntry


class LoanType(str, Enum):
    TERM_LOAN = "TERM_LOAN"
    REVOLVING = "REVOLVING"
    SHAREHOLDER_LOAN = "SHAREHOLDER_LOAN"
    LINE_OF_CREDIT = "LINE_OF_CREDIT"


class LoanRepaymentFrequency(str, Enum):
    MONTHLY = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    ANNUAL = "ANNUAL"
    BULLET = "BULLET"


class LoanAmortizationMethod(str, Enum):
    EQUAL_PAYMENT = "EQUAL_PAYMENT"
    EQUAL_PRINCIPAL = "EQUAL_PRINCIPAL"
    INTEREST_ONLY = "INTEREST_ONLY"


class LoanFacilityStatus(str, Enum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    ACTIVE = "ACTIVE"
    PAID_OFF = "PAID_OFF"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class LoanScheduleStatus(str, Enum):
    SCHEDULED = "SCHEDULED"
    PARTIAL = "PARTIAL"
    PAID = "PAID"
    WAIVED = "WAIVED"


class LoanTransactionType(str, Enum):
    DISBURSEMENT = "DISBURSEMENT"
    REPAYMENT = "REPAYMENT"
    PREPAYMENT = "PREPAYMENT"
    INTEREST_ACCRUAL = "INTEREST_ACCRUAL"


class FinancingTxStatus(str, Enum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    POSTED = "POSTED"
    REJECTED = "REJECTED"


class EquityStakeholderType(str, Enum):
    FOUNDER = "FOUNDER"
    INVESTOR = "INVESTOR"
    EMPLOYEE_POOL = "EMPLOYEE_POOL"
    ENTITY = "ENTITY"


class EquityTransactionType(str, Enum):
    CAPITAL_CONTRIBUTION = "CAPITAL_CONTRIBUTION"
    SHARE_ISSUANCE = "SHARE_ISSUANCE"
    DIVIDEND_DECLARED = "DIVIDEND_DECLARED"
    DIVIDEND_PAID = "DIVIDEND_PAID"
    SHARE_TRANSFER = "SHARE_TRANSFER"
    CAPITAL_WITHDRAWAL = "CAPITAL_WITHDRAWAL"


class LoanFacility(Base, TimestampMixin):
    """Debt facility header with GL account references and Maker/Checker metadata."""

    __tablename__ = "finance_loan_facilities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    facility_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    lender_name: Mapped[str] = mapped_column(String(255), nullable=False)
    loan_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default=LoanType.TERM_LOAN.value
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    principal_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    outstanding_principal: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    annual_interest_rate: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)
    term_months: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    maturity_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    repayment_frequency: Mapped[str] = mapped_column(
        String(16), nullable=False, default=LoanRepaymentFrequency.MONTHLY.value
    )
    amortization_method: Mapped[str] = mapped_column(
        String(24), nullable=False, default=LoanAmortizationMethod.EQUAL_PAYMENT.value
    )
    liability_account_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    interest_expense_account_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    cash_account_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=LoanFacilityStatus.DRAFT.value, index=True
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    liability_account: Mapped[Account | None] = relationship(
        "Account", foreign_keys=[liability_account_id]
    )
    interest_expense_account: Mapped[Account | None] = relationship(
        "Account", foreign_keys=[interest_expense_account_id]
    )
    cash_account: Mapped[Account | None] = relationship(
        "Account", foreign_keys=[cash_account_id]
    )
    schedule_lines: Mapped[list[LoanScheduleLine]] = relationship(
        "LoanScheduleLine",
        back_populates="loan",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="LoanScheduleLine.installment_number",
    )
    transactions: Mapped[list[LoanTransaction]] = relationship(
        "LoanTransaction",
        back_populates="loan",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="LoanTransaction.tx_date",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "facility_code", name="uq_loan_facility_biz_code"),
        CheckConstraint("principal_amount > 0", name="chk_loan_principal_positive"),
        CheckConstraint("outstanding_principal >= 0", name="chk_loan_outstanding_non_negative"),
        CheckConstraint(
            "annual_interest_rate >= 0 AND annual_interest_rate <= 1",
            name="chk_loan_rate_bounds",
        ),
        CheckConstraint("term_months > 0", name="chk_loan_term_positive"),
        CheckConstraint("maturity_date >= start_date", name="chk_loan_maturity_after_start"),
        Index("ix_loan_facilities_biz_status", "business_id", "status"),
        Index("ix_loan_facilities_org_biz", "organization_id", "business_id"),
    )


class LoanScheduleLine(Base, TimestampMixin):
    """Deterministic amortization installment line."""

    __tablename__ = "finance_loan_schedule_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    loan_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_loan_facilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    installment_number: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    principal_due: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    interest_due: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    total_due: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    closing_balance: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    paid_principal: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    paid_interest: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=LoanScheduleStatus.SCHEDULED.value, index=True
    )
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    loan: Mapped[LoanFacility] = relationship("LoanFacility", back_populates="schedule_lines")
    journal_entry: Mapped[JournalEntry | None] = relationship(
        "JournalEntry", foreign_keys=[journal_entry_id]
    )

    __table_args__ = (
        UniqueConstraint("loan_id", "installment_number", name="uq_loan_schedule_installment"),
        CheckConstraint("installment_number > 0", name="chk_loan_sched_inst_positive"),
        CheckConstraint("opening_balance >= 0", name="chk_loan_sched_open_non_neg"),
        CheckConstraint("principal_due >= 0", name="chk_loan_sched_prin_non_neg"),
        CheckConstraint("interest_due >= 0", name="chk_loan_sched_int_non_neg"),
        CheckConstraint("total_due >= 0", name="chk_loan_sched_total_non_neg"),
        CheckConstraint("closing_balance >= 0", name="chk_loan_sched_close_non_neg"),
        CheckConstraint("paid_principal >= 0", name="chk_loan_sched_paid_prin_non_neg"),
        CheckConstraint("paid_interest >= 0", name="chk_loan_sched_paid_int_non_neg"),
        Index("ix_loan_sched_biz_due_status", "business_id", "due_date", "status"),
    )


class LoanTransaction(Base, TimestampMixin):
    """Maker/Checker governed loan disbursement, repayment, prepayment, or interest accrual."""

    __tablename__ = "finance_loan_transactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    loan_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_loan_facilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    schedule_line_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_loan_schedule_lines.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    tx_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    tx_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    principal_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    interest_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=FinancingTxStatus.DRAFT.value, index=True
    )
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    loan: Mapped[LoanFacility] = relationship("LoanFacility", back_populates="transactions")
    journal_entry: Mapped[JournalEntry | None] = relationship(
        "JournalEntry", foreign_keys=[journal_entry_id]
    )

    __table_args__ = (
        CheckConstraint("principal_amount >= 0", name="chk_loan_tx_prin_non_neg"),
        CheckConstraint("interest_amount >= 0", name="chk_loan_tx_int_non_neg"),
        CheckConstraint("total_amount > 0", name="chk_loan_tx_total_positive"),
        Index("ix_loan_tx_biz_status_date", "business_id", "status", "tx_date"),
    )


class EquityStakeholder(Base, TimestampMixin):
    """Shareholder / capital-account holder in the business cap table."""

    __tablename__ = "finance_equity_stakeholders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stakeholder_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    stakeholder_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default=EquityStakeholderType.FOUNDER.value
    )
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    share_class: Mapped[str] = mapped_column(String(64), nullable=False, default="ORDINARY")
    shares_held: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    capital_contributed: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "business_id", "stakeholder_code", name="uq_equity_stakeholder_biz_code"
        ),
        CheckConstraint("shares_held >= 0", name="chk_equity_shares_non_neg"),
        CheckConstraint("capital_contributed >= 0", name="chk_equity_capital_non_neg"),
        Index("ix_equity_stakeholders_biz_active", "business_id", "is_active"),
        Index("ix_equity_stakeholders_org_biz", "organization_id", "business_id"),
    )


class EquityTransaction(Base, TimestampMixin):
    """Maker/Checker governed equity ledger event."""

    __tablename__ = "finance_equity_transactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stakeholder_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_equity_stakeholders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    counterparty_stakeholder_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_equity_stakeholders.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    tx_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    tx_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    share_count: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    price_per_share: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=FinancingTxStatus.DRAFT.value, index=True
    )
    equity_account_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    cash_account_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    stakeholder: Mapped[EquityStakeholder] = relationship(
        "EquityStakeholder", foreign_keys=[stakeholder_id]
    )
    counterparty_stakeholder: Mapped[EquityStakeholder | None] = relationship(
        "EquityStakeholder", foreign_keys=[counterparty_stakeholder_id]
    )
    equity_account: Mapped[Account | None] = relationship(
        "Account", foreign_keys=[equity_account_id]
    )
    cash_account: Mapped[Account | None] = relationship(
        "Account", foreign_keys=[cash_account_id]
    )
    journal_entry: Mapped[JournalEntry | None] = relationship(
        "JournalEntry", foreign_keys=[journal_entry_id]
    )

    __table_args__ = (
        CheckConstraint("share_count >= 0", name="chk_equity_tx_shares_non_neg"),
        CheckConstraint("amount >= 0", name="chk_equity_tx_amount_non_neg"),
        CheckConstraint(
            "price_per_share IS NULL OR price_per_share >= 0",
            name="chk_equity_tx_pps_non_neg",
        ),
        Index("ix_equity_tx_biz_status_date", "business_id", "status", "tx_date"),
    )
