"""WP-43: Multi-Warehouse & Inventory Operations ORM models.

Extends NEXUS's existing `inventory` and `finance_inventory_movements` tables
(single immutable movement ledger — no parallel stock ledger).
All operational valuation layers strictly keep `is_gl_posted = False` and
preserve Migration 027 nullable cost semantics.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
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
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

ZERO_QTY = Decimal("0.0000")


class WarehouseType(str, Enum):
    STANDARD = "STANDARD"
    DISTRIBUTION = "DISTRIBUTION"
    RETAIL = "RETAIL"
    QUARANTINE = "QUARANTINE"
    TRANSIT = "TRANSIT"


class WarehouseStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class WarehouseAccessLevel(str, Enum):
    READ = "READ"
    OPERATE = "OPERATE"
    APPROVE = "APPROVE"


class TransferStatus(str, Enum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    DISPATCHED = "DISPATCHED"
    IN_TRANSIT = "IN_TRANSIT"
    PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"


class ReservationStatus(str, Enum):
    ACTIVE = "ACTIVE"
    PARTIAL = "PARTIAL"
    CONSUMED = "CONSUMED"
    RELEASED = "RELEASED"
    CANCELLED = "CANCELLED"


class StockCountType(str, Enum):
    CYCLE = "CYCLE"
    FULL = "FULL"


class StockCountStatus(str, Enum):
    DRAFT = "DRAFT"
    IN_PROGRESS = "IN_PROGRESS"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class ValuationMethod(str, Enum):
    WEIGHTED_AVERAGE = "WEIGHTED_AVERAGE"
    FIFO = "FIFO"


class UnitOfMeasure(Base, TimestampMixin):
    """Configurable per-business unit of measure supporting decimal precision."""

    __tablename__ = "inv_units_of_measure"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    precision_decimals: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    allow_fractional: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_inv_uom_biz_code"),
        CheckConstraint(
            "precision_decimals >= 0 AND precision_decimals <= 4",
            name="chk_inv_uom_precision_range",
        ),
    )


class UomConversion(Base, TimestampMixin):
    """Explicit conversion factor between two business-scoped UoMs."""

    __tablename__ = "inv_uom_conversions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_uom_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_units_of_measure.id", ondelete="CASCADE"), nullable=False, index=True
    )
    to_uom_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_units_of_measure.id", ondelete="CASCADE"), nullable=False, index=True
    )
    factor: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)

    __table_args__ = (
        UniqueConstraint("business_id", "from_uom_id", "to_uom_id", name="uq_inv_uom_conv_pair"),
        CheckConstraint("factor > 0", name="chk_inv_uom_conv_factor_pos"),
    )


class Warehouse(Base, TimestampMixin):
    """Physical or logical warehouse site owned by a tenant business."""

    __tablename__ = "inv_warehouses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    warehouse_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default=WarehouseType.STANDARD.value
    )
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    manager_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=WarehouseStatus.ACTIVE.value, index=True
    )
    allow_negative_stock: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    locations: Mapped[list[StorageLocation]] = relationship(
        "StorageLocation", back_populates="warehouse", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_inv_warehouse_biz_code"),
        Index("ix_inv_warehouses_biz_status", "business_id", "status"),
    )


class StorageLocation(Base, TimestampMixin):
    """Structured storage hierarchy (zone / aisle / rack / shelf / bin) inside a warehouse."""

    __tablename__ = "inv_storage_locations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(48), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    zone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    aisle: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rack: Mapped[str | None] = mapped_column(String(32), nullable=True)
    shelf: Mapped[str | None] = mapped_column(String(32), nullable=True)
    bin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    capacity_qty: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    is_quarantine: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    warehouse: Mapped[Warehouse] = relationship("Warehouse", back_populates="locations")

    __table_args__ = (
        UniqueConstraint("warehouse_id", "code", name="uq_inv_location_wh_code"),
        CheckConstraint("capacity_qty IS NULL OR capacity_qty >= 0", name="chk_inv_loc_cap_non_neg"),
    )


class WarehouseUserAccess(Base, TimestampMixin):
    """Optional warehouse-level ACL entries restricting non-owner access."""

    __tablename__ = "inv_warehouse_access"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    access_level: Mapped[str] = mapped_column(
        String(16), nullable=False, default=WarehouseAccessLevel.READ.value
    )

    __table_args__ = (
        UniqueConstraint("warehouse_id", "user_id", name="uq_inv_wh_access_user"),
    )


class WarehouseStockBalance(Base, TimestampMixin):
    """Per-location stock balance row derived exclusively from controlled movements."""

    __tablename__ = "inv_stock_balances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    location_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    uom_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("inv_units_of_measure.id", ondelete="SET NULL"), nullable=True
    )
    on_hand_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    reserved_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    in_transit_in_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    quarantined_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    damaged_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    reorder_level: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    reorder_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    last_movement_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def available_qty(self) -> Decimal:
        """Usable stock excluding reserved, quarantined, damaged, and in-transit units."""
        return (
            Decimal(str(self.on_hand_qty))
            - Decimal(str(self.reserved_qty))
            - Decimal(str(self.quarantined_qty))
            - Decimal(str(self.damaged_qty))
        ).quantize(Decimal("0.0001"))

    __table_args__ = (
        UniqueConstraint(
            "business_id", "warehouse_id", "location_id", "product_id",
            name="uq_inv_balance_biz_wh_loc_prod",
        ),
        CheckConstraint("reserved_qty >= 0", name="chk_inv_bal_reserved_non_neg"),
        CheckConstraint("in_transit_in_qty >= 0", name="chk_inv_bal_transit_non_neg"),
        CheckConstraint("quarantined_qty >= 0", name="chk_inv_bal_quar_non_neg"),
        CheckConstraint("damaged_qty >= 0", name="chk_inv_bal_dmg_non_neg"),
        CheckConstraint("reorder_level >= 0", name="chk_inv_bal_reorder_lvl_non_neg"),
        CheckConstraint("reorder_qty >= 0", name="chk_inv_bal_reorder_qty_non_neg"),
        Index("ix_inv_bal_biz_prod", "business_id", "product_id"),
    )


class StockTransfer(Base, TimestampMixin):
    """Controlled inter-warehouse transfer with dispatch, in-transit, and partial receipt tracking."""

    __tablename__ = "inv_stock_transfers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transfer_number: Mapped[str] = mapped_column(String(64), nullable=False)
    source_warehouse_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    destination_warehouse_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    transfer_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_arrival_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=TransferStatus.DRAFT.value, index=True
    )
    dispatch_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    receipt_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    dispatched_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    lines: Mapped[list[StockTransferLine]] = relationship(
        "StockTransferLine", back_populates="transfer", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "transfer_number", name="uq_inv_transfer_biz_num"),
        CheckConstraint(
            "source_warehouse_id <> destination_warehouse_id",
            name="chk_inv_transfer_distinct_wh",
        ),
        Index("ix_inv_transfers_biz_status", "business_id", "status"),
    )


class StockTransferLine(Base):
    __tablename__ = "inv_stock_transfer_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    transfer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_stock_transfers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_location_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False
    )
    destination_location_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False
    )
    uom_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("inv_units_of_measure.id", ondelete="SET NULL"), nullable=True
    )
    quantity_requested: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    quantity_dispatched: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    quantity_received: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    quantity_damaged: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    quantity_missing: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")

    transfer: Mapped[StockTransfer] = relationship("StockTransfer", back_populates="lines")

    __table_args__ = (
        CheckConstraint("quantity_requested > 0", name="chk_inv_tline_req_pos"),
        CheckConstraint("quantity_dispatched >= 0", name="chk_inv_tline_disp_non_neg"),
        CheckConstraint("quantity_received >= 0", name="chk_inv_tline_recv_non_neg"),
        CheckConstraint("quantity_damaged >= 0", name="chk_inv_tline_dmg_non_neg"),
        CheckConstraint("quantity_missing >= 0", name="chk_inv_tline_miss_non_neg"),
    )


class StockReservation(Base, TimestampMixin):
    """Explicit stock reservation protecting available quantity from double allocation."""

    __tablename__ = "inv_stock_reservations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reservation_number: Mapped[str] = mapped_column(String(64), nullable=False)
    warehouse_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    location_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    uom_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("inv_units_of_measure.id", ondelete="SET NULL"), nullable=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    consumed_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_QTY)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="MANUAL")
    source_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ReservationStatus.ACTIVE.value, index=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("business_id", "reservation_number", name="uq_inv_res_biz_num"),
        CheckConstraint("quantity > 0", name="chk_inv_res_qty_pos"),
        CheckConstraint("consumed_qty >= 0", name="chk_inv_res_consumed_non_neg"),
        CheckConstraint("consumed_qty <= quantity", name="chk_inv_res_consumed_le_qty"),
    )


class StockCount(Base, TimestampMixin):
    """Cycle or full physical count workflow gated by Maker/Checker approval."""

    __tablename__ = "inv_stock_counts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    count_number: Mapped[str] = mapped_column(String(64), nullable=False)
    warehouse_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    count_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default=StockCountType.CYCLE.value
    )
    count_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=StockCountStatus.DRAFT.value, index=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    lines: Mapped[list[StockCountLine]] = relationship(
        "StockCountLine", back_populates="stock_count", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "count_number", name="uq_inv_count_biz_num"),
    )


class StockCountLine(Base):
    __tablename__ = "inv_stock_count_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    count_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_stock_counts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    location_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    expected_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    counted_qty: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    variance_qty: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    adjustment_movement_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("finance_inventory_movements.id", ondelete="SET NULL"), nullable=True
    )

    stock_count: Mapped[StockCount] = relationship("StockCount", back_populates="lines")

    __table_args__ = (
        UniqueConstraint("count_id", "location_id", "product_id", name="uq_inv_count_line_loc_prod"),
        CheckConstraint("counted_qty IS NULL OR counted_qty >= 0", name="chk_inv_cline_counted_non_neg"),
    )


class InventoryValuationLayer(Base, TimestampMixin):
    """Operational cost layer supporting FIFO and weighted-average valuation without GL posting."""

    __tablename__ = "inv_valuation_layers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    location_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("inv_storage_locations.id", ondelete="SET NULL"), nullable=True
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    movement_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("finance_inventory_movements.id", ondelete="SET NULL"), nullable=True, index=True
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    valuation_method: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ValuationMethod.FIFO.value
    )
    qty_received: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    qty_remaining: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    layer_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    valuation_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    is_gl_posted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    __table_args__ = (
        CheckConstraint("qty_received > 0", name="chk_inv_val_rec_pos"),
        CheckConstraint("qty_remaining >= 0", name="chk_inv_val_rem_non_neg"),
        CheckConstraint("qty_remaining <= qty_received", name="chk_inv_val_rem_le_rec"),
        CheckConstraint("unit_cost IS NULL OR unit_cost >= 0", name="chk_inv_val_cost_non_neg"),
        Index("ix_inv_val_biz_wh_prod_date", "business_id", "warehouse_id", "product_id", "valuation_date"),
    )
