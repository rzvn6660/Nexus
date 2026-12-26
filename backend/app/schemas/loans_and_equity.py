"""Pydantic v2 schemas for WP-40 Loans, Debt Amortization, and Equity Ledger."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.finance.loans_and_equity import (
    EquityStakeholderType,
    EquityTransactionType,
    LoanAmortizationMethod,
    LoanRepaymentFrequency,
    LoanTransactionType,
    LoanType,
)


def _normalize_currency(value: str) -> str:
    clean = value.strip().upper()
    if len(clean) != 3 or not clean.isalpha():
        raise ValueError("Currency must be a 3-letter ISO code (e.g., AED, USD).")
    return clean


class LoanFacilityCreate(BaseModel):
    facility_code: str = Field(..., min_length=1, max_length=64)
    lender_name: str = Field(..., min_length=1, max_length=255)
    loan_type: LoanType = LoanType.TERM_LOAN
    currency: str = Field(default="AED", min_length=3, max_length=3)
    principal_amount: Decimal = Field(..., gt=0)
    annual_interest_rate: Decimal = Field(..., ge=0, le=1)
    term_months: int = Field(..., gt=0, le=600)
    start_date: date
    repayment_frequency: LoanRepaymentFrequency = LoanRepaymentFrequency.MONTHLY
    amortization_method: LoanAmortizationMethod = LoanAmortizationMethod.EQUAL_PAYMENT
    liability_account_id: str | None = None
    interest_expense_account_id: str | None = None
    cash_account_id: str | None = None
    notes: str | None = Field(default=None, max_length=500)

    _currency = field_validator("currency")(_normalize_currency)


class LoanScheduleLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    installment_number: int
    due_date: date
    opening_balance: Decimal
    principal_due: Decimal
    interest_due: Decimal
    total_due: Decimal
    closing_balance: Decimal
    paid_principal: Decimal
    paid_interest: Decimal
    status: str
    journal_entry_id: str | None = None


class LoanTransactionCreate(BaseModel):
    tx_type: LoanTransactionType
    tx_date: date
    principal_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    interest_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    schedule_line_id: str | None = None
    reference: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_amounts(self) -> LoanTransactionCreate:
        if self.principal_amount + self.interest_amount <= Decimal(0):
            raise ValueError("Transaction total (principal + interest) must be positive.")
        if self.tx_type == LoanTransactionType.DISBURSEMENT and self.interest_amount > 0:
            raise ValueError("Disbursement cannot include interest amount.")
        if self.tx_type == LoanTransactionType.INTEREST_ACCRUAL and self.principal_amount > 0:
            raise ValueError("Interest accrual cannot include principal amount.")
        return self


class LoanTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    loan_id: str
    schedule_line_id: str | None = None
    tx_type: str
    tx_date: date
    principal_amount: Decimal
    interest_amount: Decimal
    total_amount: Decimal
    currency: str
    reference: str | None = None
    status: str
    journal_entry_id: str | None = None
    created_by: str | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    rejected_by: str | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    is_self_approved: bool = False
    notes: str | None = None
    created_at: datetime


class LoanFacilityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    business_id: str
    facility_code: str
    lender_name: str
    loan_type: str
    currency: str
    principal_amount: Decimal
    outstanding_principal: Decimal
    annual_interest_rate: Decimal
    term_months: int
    start_date: date
    maturity_date: date
    repayment_frequency: str
    amortization_method: str
    liability_account_id: str | None = None
    interest_expense_account_id: str | None = None
    cash_account_id: str | None = None
    status: str
    created_by: str | None = None
    submitted_by: str | None = None
    submitted_at: datetime | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    is_self_approved: bool = False
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class LoanFacilityDetailOut(LoanFacilityOut):
    schedule_lines: list[LoanScheduleLineOut] = Field(default_factory=list)
    transactions: list[LoanTransactionOut] = Field(default_factory=list)


class ApprovalActionIn(BaseModel):
    post_to_gl: bool = False
    emergency_override: bool = False
    emergency_reason: str | None = Field(default=None, max_length=500)


class RejectActionIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class EquityStakeholderCreate(BaseModel):
    stakeholder_code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=255)
    stakeholder_type: EquityStakeholderType = EquityStakeholderType.FOUNDER
    email: str | None = Field(default=None, max_length=255)
    share_class: str = Field(default="ORDINARY", min_length=1, max_length=64)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=500)

    _currency = field_validator("currency")(_normalize_currency)


class EquityStakeholderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    business_id: str
    stakeholder_code: str
    name: str
    stakeholder_type: str
    email: str | None = None
    share_class: str
    shares_held: Decimal
    capital_contributed: Decimal
    currency: str
    is_active: bool
    ownership_percent: Decimal = Decimal("0.0000")
    created_by: str | None = None
    notes: str | None = None
    created_at: datetime


class EquityTransactionCreate(BaseModel):
    stakeholder_id: str
    counterparty_stakeholder_id: str | None = None
    tx_type: EquityTransactionType
    tx_date: date
    share_count: Decimal = Field(default=Decimal("0.0000"), ge=0)
    amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    price_per_share: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    reference: str | None = Field(default=None, max_length=128)
    equity_account_id: str | None = None
    cash_account_id: str | None = None
    notes: str | None = Field(default=None, max_length=500)

    _currency = field_validator("currency")(_normalize_currency)

    @model_validator(mode="after")
    def validate_event(self) -> EquityTransactionCreate:
        if self.tx_type == EquityTransactionType.SHARE_TRANSFER:
            if not self.counterparty_stakeholder_id:
                raise ValueError("SHARE_TRANSFER requires counterparty_stakeholder_id.")
            if self.counterparty_stakeholder_id == self.stakeholder_id:
                raise ValueError("SHARE_TRANSFER counterparty must be a different stakeholder.")
            if self.share_count <= 0:
                raise ValueError("SHARE_TRANSFER requires share_count > 0.")
        elif self.tx_type == EquityTransactionType.SHARE_ISSUANCE:
            if self.share_count <= 0:
                raise ValueError("SHARE_ISSUANCE requires share_count > 0.")
        elif self.amount <= 0:
            raise ValueError(f"{self.tx_type.value} requires amount > 0.")
        return self


class EquityTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    business_id: str
    stakeholder_id: str
    counterparty_stakeholder_id: str | None = None
    tx_type: str
    tx_date: date
    share_count: Decimal
    amount: Decimal
    price_per_share: Decimal | None = None
    currency: str
    reference: str | None = None
    status: str
    equity_account_id: str | None = None
    cash_account_id: str | None = None
    journal_entry_id: str | None = None
    created_by: str | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    rejected_by: str | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    is_self_approved: bool = False
    notes: str | None = None
    created_at: datetime


class JournalPreviewLineOut(BaseModel):
    account_id: str | None = None
    account_code: str | None = None
    account_name: str | None = None
    role: str
    debit_amount: Decimal
    credit_amount: Decimal
    description: str


class JournalPreviewOut(BaseModel):
    source_type: str
    source_id: str
    currency: str
    posting_ready: bool
    missing_accounts: list[str] = Field(default_factory=list)
    total_debit: Decimal
    total_credit: Decimal
    is_balanced: bool
    lines: list[JournalPreviewLineOut] = Field(default_factory=list)


class MaturityBucketsOut(BaseModel):
    due_0_3m: Decimal = Decimal("0.0000")
    due_3_6m: Decimal = Decimal("0.0000")
    due_6_12m: Decimal = Decimal("0.0000")
    due_beyond_12m: Decimal = Decimal("0.0000")


class CurrencyDebtSummaryOut(BaseModel):
    currency: str
    facility_count: int
    total_principal: Decimal
    total_outstanding_principal: Decimal
    weighted_avg_interest_rate: Decimal
    due_next_12m_principal: Decimal
    due_next_12m_interest: Decimal
    due_next_12m_total: Decimal
    maturity_buckets: MaturityBucketsOut = Field(default_factory=MaturityBucketsOut)


class CurrencyEquitySummaryOut(BaseModel):
    currency: str
    stakeholder_count: int
    total_shares: Decimal
    total_capital_contributed: Decimal
    total_dividends_paid: Decimal
    total_withdrawals: Decimal


class CapitalStructureSummaryOut(BaseModel):
    business_id: str
    as_of_date: date
    debt_by_currency: list[CurrencyDebtSummaryOut] = Field(default_factory=list)
    equity_by_currency: list[CurrencyEquitySummaryOut] = Field(default_factory=list)
    pending_loan_facilities: int = 0
    pending_loan_transactions: int = 0
    pending_equity_transactions: int = 0
    note: str = "Totals are grouped per currency and never blended without FX translation."
