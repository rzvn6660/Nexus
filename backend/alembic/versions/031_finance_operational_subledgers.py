"""Operational Accounting Subledgers: AR, AP, Inventory Movements, and Fixed Assets (Phase 4B).

Revision ID: 031_finance_operational_subledgers
Revises: 030_finance_posted_journal_insert_protection
Create Date: 2026-11-20

Implements the operational subledgers for NEXUS Finance Brain:
1. finance_suppliers: Trade creditors and vendor master data.
2. finance_invoices & finance_invoice_lines: Accounts Receivable commercial billing.
3. finance_invoice_payments: AR receipts and settlement allocation.
4. finance_credit_notes & finance_credit_note_lines: Customer allowances and returns.
5. finance_vendor_bills & finance_bill_lines: Accounts Payable obligations with duplicate detection.
6. finance_bill_payments: AP disbursements and settlements.
7. finance_supplier_credit_notes: Vendor credit notes and purchase returns.
8. finance_inventory_movements: Controlled inventory movements with nullable unit cost preservation.
9. finance_fixed_assets & finance_depreciation_schedules: Capital asset register and deterministic straight-line schedules.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "031_finance_operational_subledgers"
down_revision: Union[str, None] = "030_finance_posted_journal_insert_protection"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. finance_suppliers
    op.create_table(
        "finance_suppliers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("supplier_code", sa.String(32), nullable=False),
        sa.Column("supplier_name", sa.String(255), nullable=False),
        sa.Column("tax_id", sa.String(64), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("phone", sa.String(64), nullable=True),
        sa.Column("payment_terms", sa.String(32), nullable=False, server_default="NET_30"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "supplier_code", name="uq_finance_suppliers_biz_code"),
    )
    op.create_index("ix_finance_suppliers_biz_id", "finance_suppliers", ["business_id"])
    op.create_index("ix_finance_suppliers_biz_code", "finance_suppliers", ["business_id", "supplier_code"])
    op.create_index("ix_finance_suppliers_biz_active", "finance_suppliers", ["business_id", "is_active"])

    # 2. finance_invoices
    op.create_table(
        "finance_invoices",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("invoice_number", sa.String(64), nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("payment_terms", sa.String(32), nullable=False, server_default="NET_30"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("discount_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("amount_paid", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("balance_due", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "invoice_number", name="uq_finance_invoices_biz_number"),
        sa.CheckConstraint("subtotal >= 0", name="chk_invoice_subtotal_non_negative"),
        sa.CheckConstraint("total_amount >= 0", name="chk_invoice_total_non_negative"),
        sa.CheckConstraint("amount_paid >= 0", name="chk_invoice_paid_non_negative"),
        sa.CheckConstraint("balance_due >= 0", name="chk_invoice_balance_non_negative"),
    )
    op.create_index("ix_finance_invoices_biz_id", "finance_invoices", ["business_id"])
    op.create_index("ix_finance_invoices_customer_id", "finance_invoices", ["customer_id"])
    op.create_index("ix_finance_invoices_invoice_number", "finance_invoices", ["invoice_number"])
    op.create_index("ix_finance_invoices_invoice_date", "finance_invoices", ["invoice_date"])
    op.create_index("ix_finance_invoices_due_date", "finance_invoices", ["due_date"])
    op.create_index("ix_finance_invoices_status", "finance_invoices", ["status"])
    op.create_index("ix_invoices_biz_due_status", "finance_invoices", ["business_id", "due_date", "status"])

    # 3. finance_invoice_lines
    op.create_table(
        "finance_invoice_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("invoice_id", sa.String(36), sa.ForeignKey("finance_invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False, server_default="1.0000"),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_rate", sa.Numeric(6, 4), nullable=False, server_default="0.0500"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("invoice_id", "line_number", name="uq_finance_invoice_lines_seq"),
        sa.CheckConstraint("quantity > 0", name="chk_invoice_line_quantity_positive"),
        sa.CheckConstraint("unit_price >= 0", name="chk_invoice_line_price_non_negative"),
    )
    op.create_index("ix_finance_invoice_lines_invoice_id", "finance_invoice_lines", ["invoice_id"])
    op.create_index("ix_finance_invoice_lines_account_id", "finance_invoice_lines", ["account_id"])

    # 4. finance_invoice_payments
    op.create_table(
        "finance_invoice_payments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("invoice_id", sa.String(36), sa.ForeignKey("finance_invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("payment_number", sa.String(64), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("payment_method", sa.String(32), nullable=False, server_default="BANK_TRANSFER"),
        sa.Column("reference", sa.String(128), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="POSTED"),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "payment_number", name="uq_finance_invoice_payments_biz_num"),
        sa.CheckConstraint("amount > 0", name="chk_invoice_payment_amount_positive"),
    )
    op.create_index("ix_finance_invoice_payments_biz_id", "finance_invoice_payments", ["business_id"])
    op.create_index("ix_finance_invoice_payments_invoice_id", "finance_invoice_payments", ["invoice_id"])
    op.create_index("ix_finance_invoice_payments_date", "finance_invoice_payments", ["payment_date"])

    # 5. finance_credit_notes
    op.create_table(
        "finance_credit_notes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("invoice_id", sa.String(36), sa.ForeignKey("finance_invoices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("credit_note_number", sa.String(64), nullable=False),
        sa.Column("credit_note_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("allocated_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "credit_note_number", name="uq_finance_credit_notes_biz_num"),
        sa.CheckConstraint("total_amount >= 0", name="chk_credit_note_total_non_negative"),
        sa.CheckConstraint("allocated_amount >= 0", name="chk_credit_note_allocated_non_negative"),
    )
    op.create_index("ix_finance_credit_notes_biz_id", "finance_credit_notes", ["business_id"])
    op.create_index("ix_finance_credit_notes_customer_id", "finance_credit_notes", ["customer_id"])
    op.create_index("ix_finance_credit_notes_date", "finance_credit_notes", ["credit_note_date"])

    # 6. finance_credit_note_lines
    op.create_table(
        "finance_credit_note_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("credit_note_id", sa.String(36), sa.ForeignKey("finance_credit_notes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False, server_default="1.0000"),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_rate", sa.Numeric(6, 4), nullable=False, server_default="0.0500"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("credit_note_id", "line_number", name="uq_finance_credit_note_lines_seq"),
        sa.CheckConstraint("quantity > 0", name="chk_cn_line_qty_positive"),
        sa.CheckConstraint("unit_price >= 0", name="chk_cn_line_price_non_negative"),
    )
    op.create_index("ix_finance_cn_lines_cn_id", "finance_credit_note_lines", ["credit_note_id"])

    # 7. finance_vendor_bills
    op.create_table(
        "finance_vendor_bills",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("supplier_id", sa.String(36), sa.ForeignKey("finance_suppliers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("bill_number", sa.String(64), nullable=False),
        sa.Column("bill_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("payment_terms", sa.String(32), nullable=False, server_default="NET_30"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("amount_paid", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("balance_due", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("expense_category", sa.String(128), nullable=False, server_default="General Supplies and Administration"),
        sa.Column("tax_jurisdiction", sa.String(32), nullable=False, server_default="AE"),
        sa.Column("tax_policy_reference", sa.String(64), nullable=True),
        sa.Column("is_tax_recoverable", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("document_reference", sa.String(255), nullable=True),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "supplier_id", "bill_number", name="uq_finance_vendor_bill_ref"),
        sa.CheckConstraint("subtotal >= 0", name="chk_bill_subtotal_non_negative"),
        sa.CheckConstraint("total_amount >= 0", name="chk_bill_total_non_negative"),
        sa.CheckConstraint("amount_paid >= 0", name="chk_bill_paid_non_negative"),
        sa.CheckConstraint("balance_due >= 0", name="chk_bill_balance_non_negative"),
    )
    op.create_index("ix_finance_vendor_bills_biz_id", "finance_vendor_bills", ["business_id"])
    op.create_index("ix_finance_vendor_bills_supplier_id", "finance_vendor_bills", ["supplier_id"])
    op.create_index("ix_finance_vendor_bills_bill_date", "finance_vendor_bills", ["bill_date"])
    op.create_index("ix_finance_vendor_bills_due_date", "finance_vendor_bills", ["due_date"])
    op.create_index("ix_finance_vendor_bills_status", "finance_vendor_bills", ["status"])
    op.create_index("ix_vendor_bills_biz_due_status", "finance_vendor_bills", ["business_id", "due_date", "status"])

    # 8. finance_bill_lines
    op.create_table(
        "finance_bill_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("bill_id", sa.String(36), sa.ForeignKey("finance_vendor_bills.id", ondelete="CASCADE"), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False, server_default="1.0000"),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_rate", sa.Numeric(6, 4), nullable=False, server_default="0.0500"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("bill_id", "line_number", name="uq_finance_bill_lines_seq"),
        sa.CheckConstraint("quantity > 0", name="chk_bill_line_qty_positive"),
        sa.CheckConstraint("unit_price >= 0", name="chk_bill_line_price_non_negative"),
    )
    op.create_index("ix_finance_bill_lines_bill_id", "finance_bill_lines", ["bill_id"])
    op.create_index("ix_finance_bill_lines_account_id", "finance_bill_lines", ["account_id"])

    # 9. finance_bill_payments
    op.create_table(
        "finance_bill_payments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("bill_id", sa.String(36), sa.ForeignKey("finance_vendor_bills.id", ondelete="CASCADE"), nullable=False),
        sa.Column("payment_number", sa.String(64), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("payment_method", sa.String(32), nullable=False, server_default="BANK_TRANSFER"),
        sa.Column("reference", sa.String(128), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="POSTED"),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "payment_number", name="uq_finance_bill_payments_biz_num"),
        sa.CheckConstraint("amount > 0", name="chk_bill_payment_amount_positive"),
    )
    op.create_index("ix_finance_bill_payments_biz_id", "finance_bill_payments", ["business_id"])
    op.create_index("ix_finance_bill_payments_bill_id", "finance_bill_payments", ["bill_id"])
    op.create_index("ix_finance_bill_payments_date", "finance_bill_payments", ["payment_date"])

    # 10. finance_supplier_credit_notes
    op.create_table(
        "finance_supplier_credit_notes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("supplier_id", sa.String(36), sa.ForeignKey("finance_suppliers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("bill_id", sa.String(36), sa.ForeignKey("finance_vendor_bills.id", ondelete="SET NULL"), nullable=True),
        sa.Column("credit_note_number", sa.String(64), nullable=False),
        sa.Column("credit_note_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("subtotal", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("allocated_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "supplier_id", "credit_note_number", name="uq_finance_sup_cn_ref"),
        sa.CheckConstraint("total_amount >= 0", name="chk_sup_cn_total_non_negative"),
        sa.CheckConstraint("allocated_amount >= 0", name="chk_sup_cn_allocated_non_negative"),
    )
    op.create_index("ix_finance_sup_cn_biz_id", "finance_supplier_credit_notes", ["business_id"])
    op.create_index("ix_finance_sup_cn_supplier_id", "finance_supplier_credit_notes", ["supplier_id"])
    op.create_index("ix_finance_sup_cn_date", "finance_supplier_credit_notes", ["credit_note_date"])

    # 11. finance_inventory_movements
    op.create_table(
        "finance_inventory_movements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("movement_date", sa.Date(), nullable=False),
        sa.Column("movement_type", sa.String(32), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(18, 4), nullable=True),  # Preserves nullable cost invariant
        sa.Column("total_cost", sa.Numeric(18, 4), nullable=True),  # Preserves nullable cost invariant
        sa.Column("valuation_status", sa.String(32), nullable=False, server_default="VALUED"),
        sa.Column("reason_code", sa.String(64), nullable=True),
        sa.Column("stock_before", sa.Integer(), nullable=False),
        sa.Column("stock_after", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("reference", sa.String(128), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("quantity > 0", name="chk_inv_movement_qty_positive"),
    )
    op.create_index("ix_finance_inv_movements_biz_id", "finance_inventory_movements", ["business_id"])
    op.create_index("ix_finance_inv_movements_product_id", "finance_inventory_movements", ["product_id"])
    op.create_index("ix_finance_inv_movements_date", "finance_inventory_movements", ["movement_date"])
    op.create_index("ix_inv_movements_biz_type_date", "finance_inventory_movements", ["business_id", "movement_type", "movement_date"])

    # 12. finance_fixed_assets
    op.create_table(
        "finance_fixed_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("asset_tag", sa.String(64), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("category", sa.String(64), nullable=False, server_default="STORE_FIXTURES"),
        sa.Column("acquisition_date", sa.Date(), nullable=False),
        sa.Column("acquisition_cost", sa.Numeric(18, 4), nullable=False),
        sa.Column("salvage_value", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("useful_life_months", sa.Integer(), nullable=False),
        sa.Column("depreciation_method", sa.String(32), nullable=False, server_default="STRAIGHT_LINE"),
        sa.Column("asset_account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("accum_dep_account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("dep_expense_account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("accumulated_depreciation", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("net_book_value", sa.Numeric(18, 4), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("capitalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("capitalized_by", sa.String(64), nullable=True),
        sa.Column("acquisition_journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("disposal_date", sa.Date(), nullable=True),
        sa.Column("disposal_proceeds", sa.Numeric(18, 4), nullable=True),
        sa.Column("disposal_gain_loss", sa.Numeric(18, 4), nullable=True),
        sa.Column("disposal_journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "asset_tag", name="uq_finance_fixed_assets_biz_tag"),
        sa.CheckConstraint("acquisition_cost > 0", name="chk_asset_cost_positive"),
        sa.CheckConstraint("salvage_value >= 0", name="chk_asset_salvage_non_negative"),
        sa.CheckConstraint("useful_life_months > 0", name="chk_asset_life_positive"),
        sa.CheckConstraint("accumulated_depreciation >= 0", name="chk_asset_accum_dep_non_negative"),
    )
    op.create_index("ix_finance_fixed_assets_biz_id", "finance_fixed_assets", ["business_id"])
    op.create_index("ix_finance_fixed_assets_tag", "finance_fixed_assets", ["asset_tag"])
    op.create_index("ix_finance_fixed_assets_acq_date", "finance_fixed_assets", ["acquisition_date"])
    op.create_index("ix_finance_fixed_assets_biz_status", "finance_fixed_assets", ["business_id", "status"])

    # 13. finance_depreciation_schedules
    op.create_table(
        "finance_depreciation_schedules",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("finance_fixed_assets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("period_number", sa.Integer(), nullable=False),
        sa.Column("schedule_date", sa.Date(), nullable=False),
        sa.Column("fiscal_period_id", sa.String(36), sa.ForeignKey("finance_accounting_periods.id", ondelete="SET NULL"), nullable=True),
        sa.Column("depreciation_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("accumulated_depreciation", sa.Numeric(18, 4), nullable=False),
        sa.Column("remaining_book_value", sa.Numeric(18, 4), nullable=False),
        sa.Column("is_posted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("asset_id", "period_number", name="uq_finance_dep_schedules_seq"),
        sa.CheckConstraint("depreciation_amount >= 0", name="chk_dep_amount_non_negative"),
        sa.CheckConstraint("remaining_book_value >= 0", name="chk_dep_rem_book_non_negative"),
    )
    op.create_index("ix_finance_dep_schedules_biz_id", "finance_depreciation_schedules", ["business_id"])
    op.create_index("ix_finance_dep_schedules_asset_id", "finance_depreciation_schedules", ["asset_id"])
    op.create_index("ix_dep_schedules_biz_posted", "finance_depreciation_schedules", ["business_id", "is_posted"])


def downgrade() -> None:
    # Drop tables in reverse dependency order
    op.drop_table("finance_depreciation_schedules")
    op.drop_table("finance_fixed_assets")
    op.drop_table("finance_inventory_movements")
    op.drop_table("finance_supplier_credit_notes")
    op.drop_table("finance_bill_payments")
    op.drop_table("finance_bill_lines")
    op.drop_table("finance_vendor_bills")
    op.drop_table("finance_credit_note_lines")
    op.drop_table("finance_credit_notes")
    op.drop_table("finance_invoice_payments")
    op.drop_table("finance_invoice_lines")
    op.drop_table("finance_invoices")
    op.drop_table("finance_suppliers")
