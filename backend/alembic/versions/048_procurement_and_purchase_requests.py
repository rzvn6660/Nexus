"""WP-42: Procurement & Purchase Requests extension schema (10 tables, zero finance DDL changes).

Revision ID: 048_procurement_and_purchase_requests
Revises: 047_crm_and_contracts
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

revision = "048_procurement_and_purchase_requests"
down_revision = "047_crm_and_contracts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "procurement_supplier_profiles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("supplier_id", sa.String(length=36), sa.ForeignKey("finance_suppliers.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("trading_name", sa.String(length=255), nullable=True),
        sa.Column("external_reference", sa.String(length=128), nullable=True),
        sa.Column("category", sa.String(length=64), nullable=False, server_default="GENERAL"),
        sa.Column("country", sa.String(length=64), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("billing_address", sa.Text(), nullable=True),
        sa.Column("remittance_address", sa.Text(), nullable=True),
        sa.Column("bank_name", sa.String(length=128), nullable=True),
        sa.Column("bank_account_last4", sa.String(length=8), nullable=True),
        sa.Column("bank_iban_masked", sa.String(length=40), nullable=True),
        sa.Column("lifecycle_status", sa.String(length=24), nullable=False, server_default="ACTIVE"),
        sa.Column("owner_user_id", sa.String(length=64), nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for col in ("organization_id", "business_id", "supplier_id", "category", "lifecycle_status"):
        op.create_index(f"ix_procurement_supplier_profiles_{col}", "procurement_supplier_profiles", [col])
    op.create_index("ix_proc_sup_prof_biz_cat", "procurement_supplier_profiles", ["business_id", "category"])

    op.create_table(
        "procurement_supplier_contacts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("supplier_id", sa.String(length=36), sa.ForeignKey("finance_suppliers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False, server_default="SALES"),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=64), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for col in ("organization_id", "business_id", "supplier_id"):
        op.create_index(f"ix_procurement_supplier_contacts_{col}", "procurement_supplier_contacts", [col])

    op.create_table(
        "procurement_purchase_requests",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_number", sa.String(length=64), nullable=False),
        sa.Column("department", sa.String(length=128), nullable=False, server_default="Operations"),
        sa.Column("requester_id", sa.String(length=64), nullable=False),
        sa.Column("request_date", sa.Date(), nullable=False),
        sa.Column("required_by_date", sa.Date(), nullable=False),
        sa.Column("business_justification", sa.Text(), nullable=False),
        sa.Column("cost_center", sa.String(length=64), nullable=True),
        sa.Column("project_ref", sa.String(length=64), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("estimated_total", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("suggested_supplier_id", sa.String(length=36), sa.ForeignKey("finance_suppliers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_approver_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="DRAFT"),
        sa.Column("converted_po_id", sa.String(length=36), sa.ForeignKey("finance_purchase_orders.id", ondelete="SET NULL"), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("return_reason", sa.String(length=500), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "request_number", name="uq_proc_pr_biz_num"),
        sa.CheckConstraint("estimated_total >= 0", name="chk_proc_pr_total_non_neg"),
        sa.CheckConstraint("required_by_date >= request_date", name="chk_proc_pr_dates"),
    )
    for col in ("organization_id", "business_id", "request_number", "request_date", "required_by_date", "status"):
        op.create_index(f"ix_procurement_purchase_requests_{col}", "procurement_purchase_requests", [col])
    op.create_index("ix_proc_pr_biz_status", "procurement_purchase_requests", ["business_id", "status"])

    op.create_table(
        "procurement_purchase_request_lines",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("request_id", sa.String(length=36), sa.ForeignKey("procurement_purchase_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_of_measure", sa.String(length=24), nullable=False, server_default="EA"),
        sa.Column("estimated_unit_cost", sa.Numeric(18, 4), nullable=False),
        sa.Column("estimated_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.CheckConstraint("quantity > 0", name="chk_proc_pr_line_qty_pos"),
        sa.CheckConstraint("estimated_unit_cost >= 0", name="chk_proc_pr_line_cost_non_neg"),
    )
    op.create_index("ix_procurement_purchase_request_lines_request_id", "procurement_purchase_request_lines", ["request_id"])

    op.create_table(
        "procurement_quotations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rfq_reference", sa.String(length=64), nullable=True),
        sa.Column("quotation_number", sa.String(length=64), nullable=False),
        sa.Column("purchase_request_id", sa.String(length=36), sa.ForeignKey("procurement_purchase_requests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("supplier_id", sa.String(length=36), sa.ForeignKey("finance_suppliers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quote_date", sa.Date(), nullable=False),
        sa.Column("valid_until", sa.Date(), nullable=False),
        sa.Column("delivery_lead_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("payment_terms", sa.String(length=32), nullable=False, server_default="NET_30"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="RECEIVED"),
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("selection_rationale", sa.Text(), nullable=True),
        sa.Column("selected_by", sa.String(length=64), nullable=True),
        sa.Column("selected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "quotation_number", name="uq_proc_quote_biz_num"),
        sa.CheckConstraint("delivery_lead_days >= 0", name="chk_proc_quote_lead_non_neg"),
        sa.CheckConstraint("valid_until >= quote_date", name="chk_proc_quote_dates"),
        sa.CheckConstraint("total_amount >= 0", name="chk_proc_quote_total_non_neg"),
    )
    for col in ("organization_id", "business_id", "rfq_reference", "quotation_number", "purchase_request_id", "supplier_id", "status"):
        op.create_index(f"ix_procurement_quotations_{col}", "procurement_quotations", [col])

    op.create_table(
        "procurement_quotation_lines",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("quotation_id", sa.String(length=36), sa.ForeignKey("procurement_quotations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pr_line_id", sa.String(length=36), sa.ForeignKey("procurement_purchase_request_lines.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_of_measure", sa.String(length=24), nullable=False, server_default="EA"),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("tax_rate", sa.Numeric(6, 4), nullable=False, server_default="0.0000"),
        sa.Column("line_total", sa.Numeric(18, 4), nullable=False),
        sa.CheckConstraint("quantity > 0", name="chk_proc_qline_qty_pos"),
        sa.CheckConstraint("unit_price >= 0", name="chk_proc_qline_price_non_neg"),
    )
    op.create_index("ix_procurement_quotation_lines_quotation_id", "procurement_quotation_lines", ["quotation_id"])

    op.create_table(
        "procurement_po_links",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purchase_order_id", sa.String(length=36), sa.ForeignKey("finance_purchase_orders.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("purchase_request_id", sa.String(length=36), sa.ForeignKey("procurement_purchase_requests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quotation_id", sa.String(length=36), sa.ForeignKey("procurement_quotations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("payment_terms", sa.String(length=32), nullable=False, server_default="NET_30"),
        sa.Column("delivery_address", sa.Text(), nullable=True),
        sa.Column("workflow_status", sa.String(length=24), nullable=False, server_default="DRAFT"),
        sa.Column("current_version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("approved_version_number", sa.Integer(), nullable=True),
        sa.Column("submitted_by", sa.String(length=64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_by", sa.String(length=64), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for col in ("organization_id", "business_id", "purchase_order_id", "workflow_status"):
        op.create_index(f"ix_procurement_po_links_{col}", "procurement_po_links", [col])

    op.create_table(
        "procurement_po_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purchase_order_id", sa.String(length=36), sa.ForeignKey("finance_purchase_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="DRAFT"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("snapshot_json", sa.JSON(), nullable=False),
        sa.Column("change_summary", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("purchase_order_id", "version_number", name="uq_proc_po_ver_num"),
    )
    for col in ("organization_id", "business_id", "purchase_order_id"):
        op.create_index(f"ix_procurement_po_versions_{col}", "procurement_po_versions", [col])

    op.create_table(
        "procurement_receipt_meta",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("grn_id", sa.String(length=36), sa.ForeignKey("finance_goods_receipt_notes.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("warehouse_location", sa.String(length=128), nullable=False, server_default="Main Warehouse"),
        sa.Column("inspection_status", sa.String(length=24), nullable=False, server_default="PASSED"),
        sa.Column("rejected_quantity", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("damaged_quantity", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("stock_movement_ids", sa.JSON(), nullable=False),
        sa.Column("inventory_synced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("rejected_quantity >= 0", name="chk_proc_rcpt_rej_non_neg"),
        sa.CheckConstraint("damaged_quantity >= 0", name="chk_proc_rcpt_dmg_non_neg"),
    )
    for col in ("organization_id", "business_id", "grn_id"):
        op.create_index(f"ix_procurement_receipt_meta_{col}", "procurement_receipt_meta", [col])

    op.create_table(
        "procurement_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("content_type", sa.String(length=128), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(length=64), nullable=False),
        sa.Column("uploaded_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("size_bytes >= 0", name="chk_proc_doc_size_non_neg"),
    )
    for col in ("organization_id", "business_id", "entity_type", "entity_id"):
        op.create_index(f"ix_procurement_documents_{col}", "procurement_documents", [col])
    op.create_index("ix_proc_docs_biz_entity", "procurement_documents", ["business_id", "entity_type", "entity_id"])


def downgrade() -> None:
    op.drop_table("procurement_documents")
    op.drop_table("procurement_receipt_meta")
    op.drop_table("procurement_po_versions")
    op.drop_table("procurement_po_links")
    op.drop_table("procurement_quotation_lines")
    op.drop_table("procurement_quotations")
    op.drop_table("procurement_purchase_request_lines")
    op.drop_table("procurement_purchase_requests")
    op.drop_table("procurement_supplier_contacts")
    op.drop_table("procurement_supplier_profiles")
