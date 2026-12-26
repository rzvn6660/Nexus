"""WP-42 ORM Models: Universal Procurement & Purchase Requests.

Reuses existing NEXUS tables without duplicating them:
- `finance_suppliers` (extended via `procurement_supplier_profiles` + `procurement_supplier_contacts`)
- `finance_purchase_orders` & `finance_purchase_order_lines` (extended via `procurement_po_links` + `procurement_po_versions`)
- `finance_goods_receipt_notes` & `finance_goods_receipt_lines` (extended via `procurement_receipt_meta`)
- `inventory` & `finance_inventory_movements` (updated without GL posting!)
- `finance_vendor_bills` (linked + 3-way matched via existing `CommercialService.evaluate_three_way_match`)
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from uuid import uuid4

from sqlalchemy import (
    JSON,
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


class SupplierLifecycle(str, Enum):
    ACTIVE = "ACTIVE"
    ON_HOLD = "ON_HOLD"
    ARCHIVED = "ARCHIVED"


class PurchaseRequestStatus(str, Enum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED = "RETURNED"
    CONVERTED = "CONVERTED"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"


class QuotationStatus(str, Enum):
    RECEIVED = "RECEIVED"
    SHORTLISTED = "SHORTLISTED"
    SELECTED = "SELECTED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class PoWorkflowStatus(str, Enum):
    DRAFT = "DRAFT"
    REVIEW = "REVIEW"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    ISSUED = "ISSUED"
    PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED"
    RECEIVED = "RECEIVED"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"


class InspectionStatus(str, Enum):
    PENDING = "PENDING"
    PASSED = "PASSED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class ProcurementDocEntity(str, Enum):
    SUPPLIER = "SUPPLIER"
    PURCHASE_REQUEST = "PURCHASE_REQUEST"
    QUOTATION = "QUOTATION"
    PURCHASE_ORDER = "PURCHASE_ORDER"
    GOODS_RECEIPT = "GOODS_RECEIPT"
    VENDOR_BILL = "VENDOR_BILL"


class ProcurementSupplierProfile(Base, TimestampMixin):
    """Extended procurement profile for an existing `finance_suppliers` record."""

    __tablename__ = "procurement_supplier_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_suppliers.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    trading_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    external_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="GENERAL", index=True)
    country: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    billing_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    remittance_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Only masked / last-4 references stored — raw banking secrets are never persisted or audited here.
    bank_account_last4: Mapped[str | None] = mapped_column(String(8), nullable=True)
    bank_iban_masked: Mapped[str | None] = mapped_column(String(40), nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=SupplierLifecycle.ACTIVE.value, index=True
    )
    owner_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_proc_sup_prof_biz_cat", "business_id", "category"),
    )


class ProcurementSupplierContact(Base, TimestampMixin):
    """Contact person linked to an existing `finance_suppliers` record."""

    __tablename__ = "procurement_supplier_contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_suppliers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(64), nullable=False, default="SALES")
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class PurchaseRequest(Base, TimestampMixin):
    """Purchase Request (requisition) prior to quotation/PO conversion."""

    __tablename__ = "procurement_purchase_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    request_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(128), nullable=False, default="Operations")
    requester_id: Mapped[str] = mapped_column(String(64), nullable=False)
    request_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    required_by_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    business_justification: Mapped[str] = mapped_column(Text, nullable=False)
    cost_center: Mapped[str | None] = mapped_column(String(64), nullable=True)
    project_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    estimated_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    suggested_supplier_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("finance_suppliers.id", ondelete="SET NULL"), nullable=True
    )
    assigned_approver_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=PurchaseRequestStatus.DRAFT.value, index=True
    )
    converted_po_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("finance_purchase_orders.id", ondelete="SET NULL"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    return_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    lines: Mapped[list[PurchaseRequestLine]] = relationship(
        "PurchaseRequestLine",
        back_populates="request",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="PurchaseRequestLine.line_number",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "request_number", name="uq_proc_pr_biz_num"),
        CheckConstraint("estimated_total >= 0", name="chk_proc_pr_total_non_neg"),
        CheckConstraint("required_by_date >= request_date", name="chk_proc_pr_dates"),
        Index("ix_proc_pr_biz_status", "business_id", "status"),
    )


class PurchaseRequestLine(Base):
    __tablename__ = "procurement_purchase_request_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    request_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("procurement_purchase_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_of_measure: Mapped[str] = mapped_column(String(24), nullable=False, default="EA")
    estimated_unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    estimated_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    request: Mapped[PurchaseRequest] = relationship("PurchaseRequest", back_populates="lines")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_proc_pr_line_qty_pos"),
        CheckConstraint("estimated_unit_cost >= 0", name="chk_proc_pr_line_cost_non_neg"),
    )


class SupplierQuotation(Base, TimestampMixin):
    """RFQ / Supplier Quotation for side-by-side comparison & human selection."""

    __tablename__ = "procurement_quotations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rfq_reference: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    quotation_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    purchase_request_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("procurement_purchase_requests.id", ondelete="SET NULL"), nullable=True, index=True
    )
    supplier_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quote_date: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_lead_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    payment_terms: Mapped[str] = mapped_column(String(32), nullable=False, default="NET_30")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=QuotationStatus.RECEIVED.value, index=True)
    is_selected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    selection_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    selected_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    selected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    lines: Mapped[list[SupplierQuotationLine]] = relationship(
        "SupplierQuotationLine", back_populates="quotation", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "quotation_number", name="uq_proc_quote_biz_num"),
        CheckConstraint("delivery_lead_days >= 0", name="chk_proc_quote_lead_non_neg"),
        CheckConstraint("valid_until >= quote_date", name="chk_proc_quote_dates"),
        CheckConstraint("total_amount >= 0", name="chk_proc_quote_total_non_neg"),
    )


class SupplierQuotationLine(Base):
    __tablename__ = "procurement_quotation_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    quotation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("procurement_quotations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pr_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("procurement_purchase_request_lines.id", ondelete="SET NULL"), nullable=True
    )
    product_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_of_measure: Mapped[str] = mapped_column(String(24), nullable=False, default="EA")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0.0000"))
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    quotation: Mapped[SupplierQuotation] = relationship("SupplierQuotation", back_populates="lines")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_proc_qline_qty_pos"),
        CheckConstraint("unit_price >= 0", name="chk_proc_qline_price_non_neg"),
    )


class ProcurementPoLink(Base, TimestampMixin):
    """Procurement workflow & PR/Quotation link extension for `finance_purchase_orders`."""

    __tablename__ = "procurement_po_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purchase_order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_purchase_orders.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    purchase_request_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("procurement_purchase_requests.id", ondelete="SET NULL"), nullable=True
    )
    quotation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("procurement_quotations.id", ondelete="SET NULL"), nullable=True
    )
    payment_terms: Mapped[str] = mapped_column(String(32), nullable=False, default="NET_30")
    delivery_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    workflow_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=PoWorkflowStatus.DRAFT.value, index=True
    )
    current_version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    approved_version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    submitted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    issued_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class ProcurementPoVersion(Base):
    """Immutable snapshot preserving approved PO versions."""

    __tablename__ = "procurement_po_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purchase_order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    snapshot_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    change_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("purchase_order_id", "version_number", name="uq_proc_po_ver_num"),
    )


class ProcurementReceiptMeta(Base, TimestampMixin):
    """Warehouse, inspection, damage, and idempotent inventory linkage for `finance_goods_receipt_notes`."""

    __tablename__ = "procurement_receipt_meta"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    grn_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_goods_receipt_notes.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    warehouse_location: Mapped[str] = mapped_column(String(128), nullable=False, default="Main Warehouse")
    inspection_status: Mapped[str] = mapped_column(String(24), nullable=False, default=InspectionStatus.PASSED.value)
    rejected_quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    damaged_quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    stock_movement_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    inventory_synced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        CheckConstraint("rejected_quantity >= 0", name="chk_proc_rcpt_rej_non_neg"),
        CheckConstraint("damaged_quantity >= 0", name="chk_proc_rcpt_dmg_non_neg"),
    )


class ProcurementDocument(Base):
    """Secure attachment metadata stored inside tenant DATA_DIR."""

    __tablename__ = "procurement_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("size_bytes >= 0", name="chk_proc_doc_size_non_neg"),
        Index("ix_proc_docs_biz_entity", "business_id", "entity_type", "entity_id"),
    )
