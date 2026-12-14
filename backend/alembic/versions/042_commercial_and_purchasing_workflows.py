"""WP-4E: Commercial & Purchasing Workflows (Quotations, Sales Orders, POs, GRNs).

Revision ID: 042_commercial_and_purchasing_workflows
Revises: 041_finance_ws1_fx_tax_accruals
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "042_commercial_and_purchasing_workflows"
down_revision: str | None = "041_finance_ws1_fx_tax_accruals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '3000ms';")

    op.create_table(
        "finance_customer_quotations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column("customer_id", sa.Integer(), nullable=False, index=True),
        sa.Column("quotation_number", sa.String(64), nullable=False, index=True),
        sa.Column("quotation_date", sa.Date(), nullable=False, index=True),
        sa.Column("valid_until", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("converted_sales_order_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("business_id", "quotation_number", name="uq_finance_quotations_biz_num"),
    )

    op.create_table(
        "finance_customer_quotation_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("quotation_id", sa.String(36), sa.ForeignKey("finance_customer_quotations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("tax_rate", sa.Numeric(6, 4), nullable=False, server_default="0.0000"),
        sa.Column("line_subtotal", sa.Numeric(18, 4), nullable=False),
        sa.Column("line_tax", sa.Numeric(18, 4), nullable=False),
        sa.Column("line_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "finance_sales_orders",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column("customer_id", sa.Integer(), nullable=False, index=True),
        sa.Column("order_number", sa.String(64), nullable=False, index=True),
        sa.Column("order_date", sa.Date(), nullable=False, index=True),
        sa.Column("expected_delivery_date", sa.Date(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("source_quotation_id", sa.String(36), nullable=True),
        sa.Column("converted_invoice_id", sa.String(36), nullable=True),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("business_id", "order_number", name="uq_finance_sales_orders_biz_num"),
    )

    op.create_table(
        "finance_sales_order_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("sales_order_id", sa.String(36), sa.ForeignKey("finance_sales_orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("tax_rate", sa.Numeric(6, 4), nullable=False, server_default="0.0000"),
        sa.Column("line_subtotal", sa.Numeric(18, 4), nullable=False),
        sa.Column("line_tax", sa.Numeric(18, 4), nullable=False),
        sa.Column("line_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "finance_purchase_orders",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column("supplier_id", sa.String(36), sa.ForeignKey("finance_suppliers.id", ondelete="RESTRICT"), nullable=False, index=True),
        sa.Column("po_number", sa.String(64), nullable=False, index=True),
        sa.Column("order_date", sa.Date(), nullable=False, index=True),
        sa.Column("expected_date", sa.Date(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("converted_bill_id", sa.String(36), nullable=True),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("business_id", "po_number", name="uq_finance_purchase_orders_biz_num"),
    )

    op.create_table(
        "finance_purchase_order_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("purchase_order_id", sa.String(36), sa.ForeignKey("finance_purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("quantity_ordered", sa.Numeric(18, 4), nullable=False),
        sa.Column("quantity_received", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("tax_rate", sa.Numeric(6, 4), nullable=False, server_default="0.0000"),
        sa.Column("line_subtotal", sa.Numeric(18, 4), nullable=False),
        sa.Column("line_tax", sa.Numeric(18, 4), nullable=False),
        sa.Column("line_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "finance_goods_receipt_notes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False, index=True),
        sa.Column("purchase_order_id", sa.String(36), sa.ForeignKey("finance_purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("supplier_id", sa.String(36), nullable=False, index=True),
        sa.Column("grn_number", sa.String(64), nullable=False, index=True),
        sa.Column("receipt_date", sa.Date(), nullable=False, index=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="POSTED"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("linked_bill_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("business_id", "grn_number", name="uq_finance_grn_biz_num"),
    )

    op.create_table(
        "finance_goods_receipt_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("grn_id", sa.String(36), sa.ForeignKey("finance_goods_receipt_notes.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("po_line_id", sa.String(36), sa.ForeignKey("finance_purchase_order_lines.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("quantity_received", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("finance_goods_receipt_lines")
    op.drop_table("finance_goods_receipt_notes")
    op.drop_table("finance_purchase_order_lines")
    op.drop_table("finance_purchase_orders")
    op.drop_table("finance_sales_order_lines")
    op.drop_table("finance_sales_orders")
    op.drop_table("finance_customer_quotation_lines")
    op.drop_table("finance_customer_quotations")
