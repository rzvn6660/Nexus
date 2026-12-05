"""Fixed Assets and Depreciation ORM models for NEXUS Finance Brain (Phase 4B).

Implements Asset Acquisition, Capitalization, Category Lifespan Policies,
Deterministic Straight-Line Depreciation Schedules, Disposals, Impairments,
and General Ledger posting controls.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import List, Optional, TYPE_CHECKING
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
    from app.models.finance.period import AccountingPeriod
    from app.models.finance.journal import JournalEntry


class AssetCategory(str, Enum):
    """Standard commercial fixed-asset classifications."""
    STORE_FIXTURES = "STORE_FIXTURES"
    IT_EQUIPMENT = "IT_EQUIPMENT"
    VEHICLES = "VEHICLES"
    FURNITURE = "FURNITURE"
    LEASEHOLD_IMPROVEMENTS = "LEASEHOLD_IMPROVEMENTS"


class AssetStatus(str, Enum):
    """Enforced lifecycle states for capital assets."""
    DRAFT = "DRAFT"
    CAPITALIZED = "CAPITALIZED"
    DISPOSED = "DISPOSED"
    IMPAIRED = "IMPAIRED"


class DepreciationMethod(str, Enum):
    """Standard accounting depreciation methods."""
    STRAIGHT_LINE = "STRAIGHT_LINE"


class FixedAsset(Base, TimestampMixin):
    """
    Fixed Asset Register item tracking historical acquisition cost,
    accumulated depreciation, net book value, and general ledger links.
    """
    __tablename__ = "finance_fixed_assets"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    asset_tag: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="Unique asset tag e.g. FA-2026-00001"
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(
        String(64), default=AssetCategory.STORE_FIXTURES.value, nullable=False
    )
    acquisition_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    acquisition_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, doc="Historical capitalization cost"
    )
    salvage_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False, doc="Estimated residual value at end of useful life"
    )
    useful_life_months: Mapped[int] = mapped_column(
        Integer, nullable=False, doc="Duration of asset utility in months (e.g. 60 for 5 years)"
    )
    depreciation_method: Mapped[str] = mapped_column(
        String(32), default=DepreciationMethod.STRAIGHT_LINE.value, nullable=False
    )
    asset_account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        doc="Balance Sheet fixed asset cost account (e.g. 1500)",
    )
    accum_dep_account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        doc="Balance Sheet contra-asset account (e.g. 1700)",
    )
    dep_expense_account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        doc="Income Statement depreciation expense account (e.g. 6700)",
    )
    accumulated_depreciation: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    net_book_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, doc="Acquisition cost minus accumulated depreciation"
    )
    status: Mapped[str] = mapped_column(
        String(32), default=AssetStatus.DRAFT.value, index=True, nullable=False
    )
    capitalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    capitalized_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    disposed_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    disposed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    acquisition_journal_entry_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    disposal_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    disposal_proceeds: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    disposal_gain_loss: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    disposal_journal_entry_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Relationships
    asset_account: Mapped["Account"] = relationship("Account", foreign_keys=[asset_account_id])
    accum_dep_account: Mapped["Account"] = relationship("Account", foreign_keys=[accum_dep_account_id])
    dep_expense_account: Mapped["Account"] = relationship("Account", foreign_keys=[dep_expense_account_id])
    acquisition_journal: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[acquisition_journal_entry_id])
    disposal_journal: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[disposal_journal_entry_id])
    schedules: Mapped[List["DepreciationSchedule"]] = relationship(
        "DepreciationSchedule",
        back_populates="asset",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="DepreciationSchedule.period_number",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "asset_tag", name="uq_finance_fixed_assets_biz_tag"),
        CheckConstraint("acquisition_cost > 0", name="chk_asset_cost_positive"),
        CheckConstraint("salvage_value >= 0", name="chk_asset_salvage_non_negative"),
        CheckConstraint("useful_life_months > 0", name="chk_asset_life_positive"),
        CheckConstraint("accumulated_depreciation >= 0", name="chk_asset_accum_dep_non_negative"),
        Index("ix_finance_fixed_assets_biz_status", "business_id", "status"),
    )

    def update_book_value(self) -> None:
        """Update net book value based on acquisition cost and accumulated depreciation."""
        self.net_book_value = (self.acquisition_cost - self.accumulated_depreciation).quantize(Decimal("0.0001"))


class DepreciationSchedule(Base, TimestampMixin):
    """
    Deterministic monthly depreciation schedule line for a capitalized asset.
    """
    __tablename__ = "finance_depreciation_schedules"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    asset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_fixed_assets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    period_number: Mapped[int] = mapped_column(Integer, nullable=False)
    schedule_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    fiscal_period_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_accounting_periods.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    depreciation_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )
    accumulated_depreciation: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )
    remaining_book_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )
    is_posted: Mapped[bool] = mapped_column(
        Boolean, default=False, index=True, nullable=False
    )
    journal_entry_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        doc="Linked general ledger monthly depreciation journal voucher",
    )

    # Relationships
    asset: Mapped["FixedAsset"] = relationship("FixedAsset", back_populates="schedules")
    fiscal_period: Mapped[Optional["AccountingPeriod"]] = relationship("AccountingPeriod", foreign_keys=[fiscal_period_id])
    journal_entry: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[journal_entry_id])

    __table_args__ = (
        UniqueConstraint("asset_id", "period_number", name="uq_finance_dep_schedules_seq"),
        CheckConstraint("depreciation_amount >= 0", name="chk_dep_amount_non_negative"),
        CheckConstraint("remaining_book_value >= 0", name="chk_dep_rem_book_non_negative"),
        Index("ix_dep_schedules_biz_posted", "business_id", "is_posted"),
    )
