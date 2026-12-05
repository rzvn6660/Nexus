"""Chart of Accounts (COA) ORM models for NEXUS Finance Brain (Phase 4A).

Establishes the foundational general ledger account hierarchy, normal balance
classification, account types, and multi-tenant scoping.
"""

from enum import Enum
from typing import List, Optional
from uuid import uuid4
from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class AccountType(str, Enum):
    """Primary accounting classification per GAAP / IFRS standards."""
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"
    EQUITY = "EQUITY"
    REVENUE = "REVENUE"
    EXPENSE = "EXPENSE"


class NormalBalance(str, Enum):
    """The standard polarity of account balance increases."""
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class AccountSubtype(str, Enum):
    """Granular classification for financial statement presentation."""
    # Assets
    CASH_AND_EQUIVALENTS = "CASH_AND_EQUIVALENTS"
    ACCOUNTS_RECEIVABLE = "ACCOUNTS_RECEIVABLE"
    INVENTORY = "INVENTORY"
    PREPAID_EXPENSES = "PREPAID_EXPENSES"
    FIXED_ASSETS = "FIXED_ASSETS"
    ACCUMULATED_DEPRECIATION = "ACCUMULATED_DEPRECIATION"
    OTHER_ASSETS = "OTHER_ASSETS"
    SUSPENSE = "SUSPENSE"
    
    # Liabilities
    ACCOUNTS_PAYABLE = "ACCOUNTS_PAYABLE"
    SALES_TAX_PAYABLE = "SALES_TAX_PAYABLE"
    ACCRUED_EXPENSES = "ACCRUED_EXPENSES"
    SHORT_TERM_DEBT = "SHORT_TERM_DEBT"
    LONG_TERM_DEBT = "LONG_TERM_DEBT"
    OTHER_LIABILITIES = "OTHER_LIABILITIES"
    
    # Equity
    OWNER_CAPITAL = "OWNER_CAPITAL"
    RETAINED_EARNINGS = "RETAINED_EARNINGS"
    CURRENT_YEAR_EARNINGS = "CURRENT_YEAR_EARNINGS"
    DIVIDENDS_PAID = "DIVIDENDS_PAID"
    
    # Revenue
    OPERATING_REVENUE = "OPERATING_REVENUE"
    SALES_DISCOUNTS = "SALES_DISCOUNTS"
    SALES_RETURNS = "SALES_RETURNS"
    OTHER_INCOME = "OTHER_INCOME"
    FINANCE_INCOME = "FINANCE_INCOME"
    
    # Expense
    COST_OF_GOODS_SOLD = "COST_OF_GOODS_SOLD"
    OPERATING_EXPENSE = "OPERATING_EXPENSE"
    PAYROLL_EXPENSE = "PAYROLL_EXPENSE"
    DEPRECIATION_EXPENSE = "DEPRECIATION_EXPENSE"
    FINANCE_EXPENSE = "FINANCE_EXPENSE"
    TAX_EXPENSE = "TAX_EXPENSE"


class Account(Base, TimestampMixin):
    """
    General Ledger Account within the Chart of Accounts.
    
    Every financial transaction posted to the General Ledger references
    at least two active Accounts belonging to the same tenant Business.
    """
    __tablename__ = "finance_accounts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business workspace ownership"
    )
    account_code: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False, doc="Standard numeric account code (e.g. 1010, 4010)"
    )
    account_name: Mapped[str] = mapped_column(
        String(128), nullable=False, doc="Formal account title"
    )
    description: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, doc="Purpose and scope of account"
    )
    account_type: Mapped[str] = mapped_column(
        String(32), nullable=False, doc="ASSET, LIABILITY, EQUITY, REVENUE, EXPENSE"
    )
    account_subtype: Mapped[str] = mapped_column(
        String(64), nullable=False, default=AccountSubtype.OTHER_ASSETS.value
    )
    normal_balance: Mapped[str] = mapped_column(
        String(16), nullable=False, doc="DEBIT or CREDIT"
    )
    parent_account_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        doc="Parent account for hierarchical aggregation",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, doc="Active accounts permit journal posting"
    )
    is_system: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, doc="System-critical accounts cannot be deleted"
    )
    is_monetary: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, doc="True if subject to foreign-exchange revaluation (OD-002)"
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="AED", nullable=False, doc="Operating currency ISO code"
    )

    # Relationships
    parent_account: Mapped[Optional["Account"]] = relationship(
        "Account",
        remote_side=[id],
        back_populates="sub_accounts",
    )
    sub_accounts: Mapped[List["Account"]] = relationship(
        "Account",
        back_populates="parent_account",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "account_code", name="uq_finance_accounts_code_per_business"),
        Index("ix_finance_accounts_biz_type", "business_id", "account_type"),
        Index("ix_finance_accounts_biz_code", "business_id", "account_code"),
    )

    @property
    def tenant_id(self) -> str:
        """Alias for business_id to support standard tenant-scoped interfaces."""
        return self.business_id

    def __repr__(self) -> str:
        return f"<Account(code='{self.account_code}', name='{self.account_name}', type='{self.account_type}')>"
