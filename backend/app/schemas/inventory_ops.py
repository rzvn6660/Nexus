"""Pydantic v2 schemas for WP-43 Multi-Warehouse & Inventory Operations."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.inventory_ops import (
    StockCountType,
    ValuationMethod,
    WarehouseAccessLevel,
    WarehouseStatus,
    WarehouseType,
)


def _norm_cur(v: str) -> str:
    clean = v.strip().upper()
    if len(clean) != 3 or not clean.isalpha():
        raise ValueError("Currency must be a 3-letter ISO code.")
    return clean


def _norm_code(v: str) -> str:
    clean = v.strip().upper()
    if not clean:
        raise ValueError("Code must not be blank.")
    return clean


class UomCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=24)
    name: str = Field(..., min_length=1, max_length=80)
    precision_decimals: int = Field(default=0, ge=0, le=4)
    allow_fractional: bool = False

    _code = field_validator("code")(_norm_code)

    @model_validator(mode="after")
    def check_precision(self) -> UomCreateIn:
        if not self.allow_fractional and self.precision_decimals > 0:
            raise ValueError("Non-fractional UoM must have precision_decimals = 0.")
        return self


class UomConversionIn(BaseModel):
    from_uom_id: str = Field(..., min_length=1, max_length=36)
    to_uom_id: str = Field(..., min_length=1, max_length=36)
    factor: Decimal = Field(..., gt=0)

    @model_validator(mode="after")
    def check_distinct(self) -> UomConversionIn:
        if self.from_uom_id == self.to_uom_id:
            raise ValueError("Source and target UoMs must differ.")
        return self


class UomConvertRequestIn(BaseModel):
    from_uom_id: str
    to_uom_id: str
    quantity: Decimal = Field(..., gt=0)


class WarehouseCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    warehouse_type: WarehouseType = WarehouseType.STANDARD
    address: str | None = None
    timezone: str = Field(default="UTC", max_length=64)
    manager_user_id: str | None = Field(default=None, max_length=64)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=64)
    allow_negative_stock: bool = False
    notes: str | None = None

    _code = field_validator("code")(_norm_code)


class WarehouseUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    warehouse_type: WarehouseType | None = None
    address: str | None = None
    timezone: str | None = Field(default=None, max_length=64)
    manager_user_id: str | None = Field(default=None, max_length=64)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=64)
    status: WarehouseStatus | None = None
    allow_negative_stock: bool | None = None
    notes: str | None = None


class WarehouseAccessGrantIn(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)
    access_level: WarehouseAccessLevel


class StorageLocationCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=48)
    name: str = Field(..., min_length=1, max_length=128)
    zone: str | None = Field(default=None, max_length=32)
    aisle: str | None = Field(default=None, max_length=32)
    rack: str | None = Field(default=None, max_length=32)
    shelf: str | None = Field(default=None, max_length=32)
    bin: str | None = Field(default=None, max_length=32)
    capacity_qty: Decimal | None = Field(default=None, ge=0)
    is_quarantine: bool = False

    _code = field_validator("code")(_norm_code)


class StorageLocationUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    zone: str | None = Field(default=None, max_length=32)
    aisle: str | None = Field(default=None, max_length=32)
    rack: str | None = Field(default=None, max_length=32)
    shelf: str | None = Field(default=None, max_length=32)
    bin: str | None = Field(default=None, max_length=32)
    capacity_qty: Decimal | None = Field(default=None, ge=0)
    is_quarantine: bool | None = None
    is_active: bool | None = None


class StockOperationIn(BaseModel):
    """Operational stock movement (opening, receipt, issue, return, quarantine, damage)."""

    warehouse_id: str = Field(..., min_length=1, max_length=36)
    location_id: str | None = Field(default=None, max_length=36)
    product_id: int
    uom_id: str | None = Field(default=None, max_length=36)
    movement_type: str = Field(..., min_length=3, max_length=32)
    quantity: Decimal = Field(..., gt=0)
    unit_cost: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    movement_date: date
    reason_code: str | None = Field(default=None, max_length=64)
    reference: str | None = Field(default=None, max_length=128)
    notes: str | None = None

    _cur = field_validator("currency")(_norm_cur)


class BalanceThresholdIn(BaseModel):
    reorder_level: Decimal = Field(..., ge=0)
    reorder_qty: Decimal = Field(default=Decimal(0), ge=0)


class TransferLineIn(BaseModel):
    product_id: int
    source_location_id: str | None = None
    destination_location_id: str | None = None
    uom_id: str | None = None
    quantity_requested: Decimal = Field(..., gt=0)
    currency: str = Field(default="AED", min_length=3, max_length=3)

    _cur = field_validator("currency")(_norm_cur)


class TransferCreateIn(BaseModel):
    transfer_number: str = Field(..., min_length=1, max_length=64)
    source_warehouse_id: str
    destination_warehouse_id: str
    transfer_date: date
    expected_arrival_date: date | None = None
    notes: str | None = None
    lines: list[TransferLineIn] = Field(..., min_length=1)

    @model_validator(mode="after")
    def check_warehouses(self) -> TransferCreateIn:
        if self.source_warehouse_id == self.destination_warehouse_id:
            raise ValueError("Source and destination warehouses must differ.")
        return self


class TransferDispatchLineIn(BaseModel):
    transfer_line_id: str
    quantity_dispatched: Decimal = Field(..., gt=0)


class TransferDispatchIn(BaseModel):
    dispatch_reference: str | None = Field(default=None, max_length=128)
    movement_date: date
    lines: list[TransferDispatchLineIn] | None = None


class TransferReceiveLineIn(BaseModel):
    transfer_line_id: str
    quantity_received: Decimal = Field(default=Decimal(0), ge=0)
    quantity_damaged: Decimal = Field(default=Decimal(0), ge=0)
    quantity_missing: Decimal = Field(default=Decimal(0), ge=0)

    @model_validator(mode="after")
    def check_total(self) -> TransferReceiveLineIn:
        if self.quantity_received + self.quantity_damaged + self.quantity_missing <= 0:
            raise ValueError("Receipt line must account for a positive quantity.")
        return self


class TransferReceiveIn(BaseModel):
    receipt_reference: str = Field(..., min_length=1, max_length=128)
    movement_date: date
    lines: list[TransferReceiveLineIn] = Field(..., min_length=1)


class ReservationCreateIn(BaseModel):
    reservation_number: str = Field(..., min_length=1, max_length=64)
    warehouse_id: str
    location_id: str | None = None
    product_id: int
    uom_id: str | None = None
    quantity: Decimal = Field(..., gt=0)
    source_type: str = Field(default="MANUAL", max_length=32)
    source_ref: str | None = Field(default=None, max_length=128)
    expires_at: datetime | None = None
    notes: str | None = None


class ReservationUpdateIn(BaseModel):
    quantity: Decimal | None = Field(default=None, gt=0)
    expires_at: datetime | None = None
    notes: str | None = None


class ReservationConsumeIn(BaseModel):
    quantity: Decimal = Field(..., gt=0)
    movement_date: date
    reference: str | None = Field(default=None, max_length=128)


class StockCountLineIn(BaseModel):
    location_id: str | None = None
    product_id: int
    counted_qty: Decimal | None = Field(default=None, ge=0)
    reason_code: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=255)


class StockCountCreateIn(BaseModel):
    count_number: str = Field(..., min_length=1, max_length=64)
    warehouse_id: str
    count_type: StockCountType = StockCountType.CYCLE
    count_date: date
    notes: str | None = None
    lines: list[StockCountLineIn] = Field(..., min_length=1)


class StockCountEntryIn(BaseModel):
    line_id: str
    counted_qty: Decimal = Field(..., ge=0)
    reason_code: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=255)


class StockCountRecordIn(BaseModel):
    lines: list[StockCountEntryIn] = Field(..., min_length=1)


class ApprovalIn(BaseModel):
    emergency_override: bool = False
    emergency_reason: str | None = Field(default=None, max_length=500)


class ReasonIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class ValuationSummaryOut(BaseModel):
    business_id: str
    valuation_method: ValuationMethod
    as_of_date: date
    totals_by_currency: list[dict[str, Any]]
    by_warehouse: list[dict[str, Any]]
    uncosted_sku_count: int
    uncosted_total_qty: str
    known_cost_sku_count: int = 0
    explicit_zero_cost_sku_count: int = 0
    not_applicable_sku_count: int = 0
    valuation_complete: bool = True
    warnings: list[str] = Field(default_factory=list)
    is_gl_posted: bool = False
    note: str = (
        "Operational inventory valuation only (NOT posted to the General Ledger). "
        "Items lacking verified cost remain uncosted per Migration 027."
    )


class InventoryBiSummaryOut(BaseModel):
    business_id: str
    as_of_date: date
    active_warehouse_count: int
    tracked_sku_count: int
    total_on_hand_qty: str
    total_reserved_qty: str
    total_in_transit_qty: str
    total_quarantined_qty: str
    total_damaged_qty: str
    total_available_qty: str
    low_stock_alert_count: int
    out_of_stock_count: int
    pending_transfer_count: int
    open_stock_count_count: int
    valuation_by_currency: list[dict[str, Any]]
    by_warehouse: list[dict[str, Any]]
    low_stock_items: list[dict[str, Any]]
    gl_posted_movement_count: int
    note: str = (
        "Operational inventory metrics and valuation are strictly separated from GL-confirmed balances. "
        "Available = On-Hand - Reserved - Quarantined - Damaged (excludes In-Transit)."
    )
