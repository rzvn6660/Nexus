"""Inventory Accounting ORM models for NEXUS Finance Brain (Phase 4B).

Implements Stock Receipts, Issues, Adjustments, and Returns with
explicit reason codes, approval workflows, and strict preservation of
Migration 027 nullable product unit costs (zero-fabrication principle).
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional, TYPE_CHECKING
from uuid import uuid4
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.product import Product
    from app.models.finance.journal import JournalEntry


class MovementType(str, Enum):
    """Categorization of operational inventory balance adjustments."""
    RECEIPT = "RECEIPT"                  # Inbound inventory purchase / supplier delivery
    ISSUE = "ISSUE"                      # Outbound sales dispatch / fulfillment
    ADJUSTMENT = "ADJUSTMENT"            # Periodic physical stocktake count reconciliation
    RETURN = "RETURN"                    # Customer return back into inventory
    SUPPLIER_RETURN = "SUPPLIER_RETURN"  # Defective / rejected goods returned to vendor
    OPENING_STOCK = "OPENING_STOCK"      # Operational opening stock snapshot (non-GL)
    TRANSFER_OUT = "TRANSFER_OUT"        # Dispatched from source warehouse to in-transit
    TRANSFER_IN = "TRANSFER_IN"          # Received into destination warehouse from in-transit
    QUARANTINE = "QUARANTINE"            # Moved into quarantine hold
    QUARANTINE_RELEASE = "QUARANTINE_RELEASE"  # Released from quarantine back to usable stock
    DAMAGE = "DAMAGE"                    # Damaged / written-down stock classification


class MovementReasonCode(str, Enum):
    """Reason classifications for inventory discrepancies and movements."""
    PURCHASE_RECEIPT = "PURCHASE_RECEIPT"
    SALES_DISPATCH = "SALES_DISPATCH"
    CUSTOMER_RETURN = "CUSTOMER_RETURN"
    SUPPLIER_RETURN = "SUPPLIER_RETURN"
    STOCKTAKE_GAIN = "STOCKTAKE_GAIN"
    STOCKTAKE_LOSS = "STOCKTAKE_LOSS"
    DAMAGED_GOODS = "DAMAGED_GOODS"
    EXPIRED = "EXPIRED"
    INTERNAL_USE = "INTERNAL_USE"
    CORRECTION = "CORRECTION"
    OPENING_STOCK = "OPENING_STOCK"
    INTER_WAREHOUSE_TRANSFER = "INTER_WAREHOUSE_TRANSFER"
    TRANSFER_SHORTAGE = "TRANSFER_SHORTAGE"
    QUARANTINE_HOLD = "QUARANTINE_HOLD"
    QUARANTINE_RELEASE = "QUARANTINE_RELEASE"


class MovementStatus(str, Enum):
    """Lifecycle stages for inventory balance adjustments."""
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    POSTED = "POSTED"
    REJECTED = "REJECTED"


class InventoryMovement(Base, TimestampMixin):
    """
    Controlled Inventory Stock Movement Record.
    
    CRITICAL COST INVARIANT:
    `unit_cost` and `total_cost` are nullable (Migration 027).
    If cost evidence is missing, `unit_cost` and `total_cost` remain NULL,
    `valuation_status` is marked 'UNCOSTED_HOLD', and COGS / valuation
    must NEVER be manufactured or assumed to be zero.
    """
    __tablename__ = "finance_inventory_movements"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    movement_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    movement_type: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, doc="Magnitude of units transferred or adjusted (strictly positive)"
    )
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True, doc="Cost per unit. NULL if unknown per Migration 027"
    )
    total_cost: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True, doc="Total financial valuation. NULL if unit_cost is NULL"
    )
    valuation_status: Mapped[str] = mapped_column(
        String(32), default="VALUED", nullable=False, doc="VALUED or UNCOSTED_HOLD"
    )
    reason_code: Mapped[Optional[str]] = mapped_column(
        String(64), index=True, nullable=True
    )
    stock_before: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, doc="On-hand physical stock prior to movement"
    )
    stock_after: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, doc="On-hand physical stock subsequent to movement"
    )
    status: Mapped[str] = mapped_column(
        String(32), default=MovementStatus.DRAFT.value, index=True, nullable=False
    )
    reference: Mapped[Optional[str]] = mapped_column(
        String(128), nullable=True, doc="Source voucher, PO number, or stocktake sheet reference"
    )
    warehouse_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("inv_warehouses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    location_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("inv_storage_locations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    uom_code: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    source_entity_type: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    source_entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    journal_entry_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        doc="Linked general ledger inventory adjustment voucher",
    )

    # Relationships
    product: Mapped["Product"] = relationship("Product")
    journal_entry: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[journal_entry_id])

    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_inv_movement_qty_positive"),
        Index("ix_inv_movements_biz_type_date", "business_id", "movement_type", "movement_date"),
    )

    def calculate_valuation(self) -> None:
        """Compute exact valuation if unit_cost is known; enforce UNCOSTED_HOLD if missing."""
        if self.unit_cost is not None:
            self.total_cost = (Decimal(str(self.quantity)) * Decimal(str(self.unit_cost))).quantize(Decimal("0.0001"))
            self.valuation_status = "VALUED"
        else:
            self.total_cost = None
            self.valuation_status = "UNCOSTED_HOLD"
