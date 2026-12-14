"""Commercial & Purchasing ORM models for NEXUS (WP-4E).

Implements Customer Quotations, Sales Orders, Purchase Orders, and Goods Receipt Notes (GRNs)
with strict tenant isolation (`business_id`), fixed-point Decimal arithmetic, and conversion
linkage to AR Invoices and AP Vendor Bills.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class CustomerQuotation(Base, TimestampMixin):
    __tablename__ = "finance_customer_quotations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    quotation_number: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    quotation_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    converted_sales_order_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    lines: Mapped[list["CustomerQuotationLine"]] = relationship(
        "CustomerQuotationLine", back_populates="quotation", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "quotation_number", name="uq_finance_quotations_biz_num"),
    )


class CustomerQuotationLine(Base, TimestampMixin):
    __tablename__ = "finance_customer_quotation_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    quotation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_customer_quotations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0.0000"), nullable=False)
    line_subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_tax: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    quotation: Mapped["CustomerQuotation"] = relationship("CustomerQuotation", back_populates="lines")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_quotation_line_qty_pos"),
        CheckConstraint("unit_price >= 0", name="chk_quotation_line_price_nonneg"),
    )


class SalesOrder(Base, TimestampMixin):
    __tablename__ = "finance_sales_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    order_number: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", nullable=False)
    source_quotation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    converted_invoice_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    lines: Mapped[list["SalesOrderLine"]] = relationship(
        "SalesOrderLine", back_populates="sales_order", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "order_number", name="uq_finance_sales_orders_biz_num"),
    )


class SalesOrderLine(Base, TimestampMixin):
    __tablename__ = "finance_sales_order_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    sales_order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_sales_orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0.0000"), nullable=False)
    line_subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_tax: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    sales_order: Mapped["SalesOrder"] = relationship("SalesOrder", back_populates="lines")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_so_line_qty_pos"),
        CheckConstraint("unit_price >= 0", name="chk_so_line_price_nonneg"),
    )


class PurchaseOrder(Base, TimestampMixin):
    __tablename__ = "finance_purchase_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    supplier_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_suppliers.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    po_number: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    expected_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", nullable=False)
    converted_bill_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        "PurchaseOrderLine", back_populates="purchase_order", cascade="all, delete-orphan", lazy="selectin"
    )
    receipts: Mapped[list["GoodsReceiptNote"]] = relationship(
        "GoodsReceiptNote", back_populates="purchase_order", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "po_number", name="uq_finance_purchase_orders_biz_num"),
    )


class PurchaseOrderLine(Base, TimestampMixin):
    __tablename__ = "finance_purchase_order_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    purchase_order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_purchase_orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity_ordered: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    quantity_received: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0.0000"), nullable=False)
    line_subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_tax: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    purchase_order: Mapped["PurchaseOrder"] = relationship("PurchaseOrder", back_populates="lines")

    __table_args__ = (
        CheckConstraint("quantity_ordered > 0", name="chk_po_line_qty_pos"),
        CheckConstraint("quantity_received >= 0", name="chk_po_line_qty_recv_nonneg"),
        CheckConstraint("unit_price >= 0", name="chk_po_line_price_nonneg"),
    )


class GoodsReceiptNote(Base, TimestampMixin):
    __tablename__ = "finance_goods_receipt_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    purchase_order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_purchase_orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    supplier_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    grn_number: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    receipt_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="POSTED", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    linked_bill_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    purchase_order: Mapped["PurchaseOrder"] = relationship("PurchaseOrder", back_populates="receipts")
    lines: Mapped[list["GoodsReceiptLine"]] = relationship(
        "GoodsReceiptLine", back_populates="grn", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "grn_number", name="uq_finance_grn_biz_num"),
    )


class GoodsReceiptLine(Base, TimestampMixin):
    __tablename__ = "finance_goods_receipt_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    grn_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_goods_receipt_notes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    po_line_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_purchase_order_lines.id", ondelete="CASCADE"), index=True, nullable=False
    )
    product_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity_received: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    grn: Mapped["GoodsReceiptNote"] = relationship("GoodsReceiptNote", back_populates="lines")

    __table_args__ = (
        CheckConstraint("quantity_received > 0", name="chk_grn_line_qty_pos"),
    )
