"""Pydantic v2 schemas for WP-42 Procurement & Purchase Requests."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.procurement import InspectionStatus, SupplierLifecycle


def _norm_cur(v: str) -> str:
    c = v.strip().upper()
    if len(c) != 3 or not c.isalpha():
        raise ValueError("Currency must be a 3-letter ISO code.")
    return c


class SupplierCreateIn(BaseModel):
    supplier_code: str = Field(..., min_length=1, max_length=32)
    supplier_name: str = Field(..., min_length=1, max_length=255)
    trading_name: str | None = Field(default=None, max_length=255)
    external_reference: str | None = Field(default=None, max_length=128)
    category: str = Field(default="GENERAL", max_length=64)
    tax_id: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    country: str | None = Field(default=None, max_length=64)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    payment_terms: str = Field(default="NET_30", max_length=32)
    billing_address: str | None = None
    remittance_address: str | None = None
    bank_name: str | None = Field(default=None, max_length=128)
    # Write-only inputs — masked to last4 immediately, never stored/returned raw
    bank_account_number: str | None = Field(default=None, max_length=64)
    bank_iban: str | None = Field(default=None, max_length=64)
    owner_user_id: str | None = Field(default=None, max_length=64)
    notes: str | None = None

    _currency = field_validator("currency")(_norm_cur)


class SupplierUpdateIn(BaseModel):
    supplier_name: str | None = Field(default=None, min_length=1, max_length=255)
    trading_name: str | None = Field(default=None, max_length=255)
    category: str | None = Field(default=None, max_length=64)
    tax_id: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    country: str | None = Field(default=None, max_length=64)
    payment_terms: str | None = Field(default=None, max_length=32)
    billing_address: str | None = None
    remittance_address: str | None = None
    bank_name: str | None = Field(default=None, max_length=128)
    bank_account_number: str | None = Field(default=None, max_length=64)
    bank_iban: str | None = Field(default=None, max_length=64)
    lifecycle_status: SupplierLifecycle | None = None
    notes: str | None = None


class SupplierContactIn(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=255)
    role: str = Field(default="SALES", max_length=64)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    is_primary: bool = False


class PrLineIn(BaseModel):
    product_id: int | None = None
    description: str = Field(..., min_length=1, max_length=255)
    quantity: Decimal = Field(..., gt=0)
    unit_of_measure: str = Field(default="EA", max_length=24)
    estimated_unit_cost: Decimal = Field(..., ge=0)
    notes: str | None = Field(default=None, max_length=255)


class PurchaseRequestCreateIn(BaseModel):
    request_number: str = Field(..., min_length=1, max_length=64)
    department: str = Field(default="Operations", max_length=128)
    request_date: date
    required_by_date: date
    business_justification: str = Field(..., min_length=3)
    cost_center: str | None = Field(default=None, max_length=64)
    project_ref: str | None = Field(default=None, max_length=64)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    suggested_supplier_id: str | None = None
    assigned_approver_id: str | None = None
    notes: str | None = None
    lines: list[PrLineIn] = Field(..., min_length=1)

    _currency = field_validator("currency")(_norm_cur)

    @model_validator(mode="after")
    def check_dates(self) -> PurchaseRequestCreateIn:
        if self.required_by_date < self.request_date:
            raise ValueError("required_by_date must be on or after request_date.")
        return self


class PurchaseRequestUpdateIn(BaseModel):
    department: str | None = None
    required_by_date: date | None = None
    business_justification: str | None = Field(default=None, min_length=3)
    cost_center: str | None = None
    project_ref: str | None = None
    suggested_supplier_id: str | None = None
    notes: str | None = None
    lines: list[PrLineIn] | None = Field(default=None, min_length=1)


class ReasonIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class ApprovalIn(BaseModel):
    emergency_override: bool = False
    emergency_reason: str | None = Field(default=None, max_length=500)


class QuotationLineIn(BaseModel):
    pr_line_id: str | None = None
    product_id: int | None = None
    description: str = Field(..., min_length=1, max_length=255)
    quantity: Decimal = Field(..., gt=0)
    unit_of_measure: str = Field(default="EA", max_length=24)
    unit_price: Decimal = Field(..., ge=0)
    tax_rate: Decimal = Field(default=Decimal("0.0000"), ge=0)


class QuotationCreateIn(BaseModel):
    rfq_reference: str | None = Field(default=None, max_length=64)
    quotation_number: str = Field(..., min_length=1, max_length=64)
    purchase_request_id: str | None = None
    supplier_id: str
    quote_date: date
    valid_until: date
    delivery_lead_days: int = Field(default=7, ge=0, le=365)
    payment_terms: str = Field(default="NET_30", max_length=32)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    notes: str | None = None
    lines: list[QuotationLineIn] = Field(..., min_length=1)

    _currency = field_validator("currency")(_norm_cur)

    @model_validator(mode="after")
    def check_dates(self) -> QuotationCreateIn:
        if self.valid_until < self.quote_date:
            raise ValueError("valid_until must be on or after quote_date.")
        return self


class SelectQuotationIn(BaseModel):
    rationale: str = Field(..., min_length=5, max_length=1000)


class PoLineIn(BaseModel):
    product_id: int | None = None
    description: str = Field(..., min_length=1, max_length=255)
    quantity: Decimal = Field(..., gt=0)
    unit_price: Decimal = Field(..., ge=0)
    tax_rate: Decimal = Field(default=Decimal("0.0000"), ge=0)


class PoCreateIn(BaseModel):
    po_number: str = Field(..., min_length=1, max_length=64)
    supplier_id: str
    purchase_request_id: str | None = None
    quotation_id: str | None = None
    order_date: date
    expected_date: date | None = None
    currency: str = Field(default="AED", min_length=3, max_length=3)
    payment_terms: str = Field(default="NET_30", max_length=32)
    delivery_address: str | None = None
    notes: str | None = None
    lines: list[PoLineIn] | None = None

    _currency = field_validator("currency")(_norm_cur)

    @model_validator(mode="after")
    def check_dates(self) -> PoCreateIn:
        if self.expected_date is not None and self.expected_date < self.order_date:
            raise ValueError("expected_date must be on or after order_date.")
        return self


class PrConvertToPoIn(BaseModel):
    po_number: str = Field(..., min_length=1, max_length=64)
    supplier_id: str | None = None
    quotation_id: str | None = None
    order_date: date | None = None
    expected_date: date | None = None
    payment_terms: str = Field(default="NET_30", max_length=32)
    delivery_address: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def check_dates(self) -> PrConvertToPoIn:
        if self.order_date is not None and self.expected_date is not None and self.expected_date < self.order_date:
            raise ValueError("expected_date must be on or after order_date.")
        return self


class PoReviseIn(BaseModel):
    delivery_address: str | None = None
    payment_terms: str | None = None
    expected_date: date | None = None
    notes: str | None = None
    change_summary: str = Field(..., min_length=3, max_length=500)


class GrnLineIn(BaseModel):
    po_line_id: str
    quantity_received: Decimal = Field(..., gt=0)


class ProcurementGrnIn(BaseModel):
    grn_number: str = Field(..., min_length=1, max_length=64)
    receipt_date: date
    warehouse_location: str = Field(default="Main Warehouse", max_length=128)
    warehouse_id: str | None = Field(default=None, max_length=36)
    location_id: str | None = Field(default=None, max_length=36)
    uom_id: str | None = Field(default=None, max_length=36)
    inspection_status: InspectionStatus = InspectionStatus.PASSED
    rejected_quantity: Decimal = Field(default=Decimal("0.0000"), ge=0)
    damaged_quantity: Decimal = Field(default=Decimal("0.0000"), ge=0)
    sync_inventory: bool = True
    notes: str | None = None
    lines: list[GrnLineIn] = Field(..., min_length=1)


class LinkBillIn(BaseModel):
    vendor_bill_id: str = Field(..., min_length=1, max_length=36)


class ProcurementCurrencySpendOut(BaseModel):
    currency: str
    requested_draft_total: Decimal
    approved_pr_total: Decimal
    ordered_po_total: Decimal
    outstanding_po_total: Decimal
    received_grn_total: Decimal
    linked_invoiced_total: Decimal
    paid_total: Decimal


class ProcurementBiSummaryOut(BaseModel):
    business_id: str
    as_of_date: date
    pr_by_status: dict[str, int]
    po_by_status: dict[str, int]
    avg_pr_approval_hours: Decimal | None = None
    overdue_po_count: int
    partial_delivery_po_count: int
    spend_by_currency: list[ProcurementCurrencySpendOut]
    spend_by_supplier: list[dict[str, Any]]
    spend_by_category: list[dict[str, Any]]
    note: str = (
        "Draft purchase requests are NOT committed spend. "
        "Requested, approved, ordered, received, invoiced, and paid amounts are reported separately per currency."
    )
