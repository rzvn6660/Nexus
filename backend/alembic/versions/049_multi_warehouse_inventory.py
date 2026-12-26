"""WP-43: Multi-Warehouse & Inventory Operations schema and decimal quantity upgrade.

Revision ID: 049_multi_warehouse_inventory
Revises: 048_procurement_and_purchase_requests
Create Date: 2026-12-25

Notes:
- Upgrades `inventory.stock_quantity`, `inventory.reorder_threshold`, and
  `finance_inventory_movements.(quantity, stock_before, stock_after)` from
  INTEGER to NUMERIC(18, 4) preserving every existing integer value exactly.
- Adds nullable warehouse/location/UoM/source columns to `finance_inventory_movements`
  so all operational movements share the single immutable inventory ledger.
- Adds 12 tenant-scoped `inv_*` tables for multi-warehouse operations.
- Preserves Migration 027 nullable cost invariants and creates ZERO GL rows.
"""

import sqlalchemy as sa
from alembic import op

revision = "049_multi_warehouse_inventory"
down_revision = "048_procurement_and_purchase_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    # 1. Create core warehouse & UoM tables first so movement FKs can reference them
    op.create_table(
        "inv_units_of_measure",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("precision_decimals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("allow_fractional", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "code", name="uq_inv_uom_biz_code"),
        sa.CheckConstraint("precision_decimals >= 0 AND precision_decimals <= 4", name="chk_inv_uom_precision_range"),
    )
    for col in ("organization_id", "business_id"):
        op.create_index(f"ix_inv_units_of_measure_{col}", "inv_units_of_measure", [col])

    op.create_table(
        "inv_uom_conversions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_uom_id", sa.String(length=36), sa.ForeignKey("inv_units_of_measure.id", ondelete="CASCADE"), nullable=False),
        sa.Column("to_uom_id", sa.String(length=36), sa.ForeignKey("inv_units_of_measure.id", ondelete="CASCADE"), nullable=False),
        sa.Column("factor", sa.Numeric(18, 8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "from_uom_id", "to_uom_id", name="uq_inv_uom_conv_pair"),
        sa.CheckConstraint("factor > 0", name="chk_inv_uom_conv_factor_pos"),
    )
    for col in ("organization_id", "business_id", "from_uom_id", "to_uom_id"):
        op.create_index(f"ix_inv_uom_conversions_{col}", "inv_uom_conversions", [col])

    op.create_table(
        "inv_warehouses",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("warehouse_type", sa.String(length=24), nullable=False, server_default="STANDARD"),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("manager_user_id", sa.String(length=64), nullable=True),
        sa.Column("contact_email", sa.String(length=255), nullable=True),
        sa.Column("contact_phone", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ACTIVE"),
        sa.Column("allow_negative_stock", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "code", name="uq_inv_warehouse_biz_code"),
    )
    for col in ("organization_id", "business_id", "status"):
        op.create_index(f"ix_inv_warehouses_{col}", "inv_warehouses", [col])
    op.create_index("ix_inv_warehouses_biz_status", "inv_warehouses", ["business_id", "status"])

    op.create_table(
        "inv_storage_locations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("warehouse_id", sa.String(length=36), sa.ForeignKey("inv_warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("zone", sa.String(length=32), nullable=True),
        sa.Column("aisle", sa.String(length=32), nullable=True),
        sa.Column("rack", sa.String(length=32), nullable=True),
        sa.Column("shelf", sa.String(length=32), nullable=True),
        sa.Column("bin", sa.String(length=32), nullable=True),
        sa.Column("capacity_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("is_quarantine", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("warehouse_id", "code", name="uq_inv_location_wh_code"),
        sa.CheckConstraint("capacity_qty IS NULL OR capacity_qty >= 0", name="chk_inv_loc_cap_non_neg"),
    )
    for col in ("organization_id", "business_id", "warehouse_id"):
        op.create_index(f"ix_inv_storage_locations_{col}", "inv_storage_locations", [col])

    # 2. Backward-compatible quantity precision upgrade on `inventory` and `finance_inventory_movements`
    if dialect == "postgresql":
        op.alter_column(
            "inventory",
            "stock_quantity",
            existing_type=sa.Integer(),
            type_=sa.Numeric(18, 4),
            existing_nullable=False,
            postgresql_using="stock_quantity::numeric(18, 4)",
        )
        op.alter_column(
            "inventory",
            "reorder_threshold",
            existing_type=sa.Integer(),
            type_=sa.Numeric(18, 4),
            existing_nullable=False,
            postgresql_using="reorder_threshold::numeric(18, 4)",
        )
        for col in ("quantity", "stock_before", "stock_after"):
            op.alter_column(
                "finance_inventory_movements",
                col,
                existing_type=sa.Integer(),
                type_=sa.Numeric(18, 4),
                existing_nullable=False,
                postgresql_using=f"{col}::numeric(18, 4)",
            )
    else:
        with op.batch_alter_table("inventory") as batch:
            batch.alter_column("stock_quantity", existing_type=sa.Integer(), type_=sa.Numeric(18, 4), existing_nullable=False)
            batch.alter_column("reorder_threshold", existing_type=sa.Integer(), type_=sa.Numeric(18, 4), existing_nullable=False)
        with op.batch_alter_table("finance_inventory_movements") as batch:
            for col in ("quantity", "stock_before", "stock_after"):
                batch.alter_column(col, existing_type=sa.Integer(), type_=sa.Numeric(18, 4), existing_nullable=False)

    # 3. Extend single immutable inventory ledger with warehouse/location/UoM/source lineage
    with op.batch_alter_table("finance_inventory_movements") as batch:
        batch.add_column(sa.Column("warehouse_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("location_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("uom_code", sa.String(length=24), nullable=True))
        batch.add_column(sa.Column("source_entity_type", sa.String(length=48), nullable=True))
        batch.add_column(sa.Column("source_entity_id", sa.String(length=64), nullable=True))
        batch.create_foreign_key(
            "fk_inv_mov_warehouse_id", "inv_warehouses", ["warehouse_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_foreign_key(
            "fk_inv_mov_location_id", "inv_storage_locations", ["location_id"], ["id"], ondelete="SET NULL"
        )
    op.create_index("ix_finance_inventory_movements_warehouse_id", "finance_inventory_movements", ["warehouse_id"])
    op.create_index("ix_finance_inventory_movements_location_id", "finance_inventory_movements", ["location_id"])

    # 4. Remaining operational tables
    op.create_table(
        "inv_warehouse_access",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("warehouse_id", sa.String(length=36), sa.ForeignKey("inv_warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("access_level", sa.String(length=16), nullable=False, server_default="READ"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("warehouse_id", "user_id", name="uq_inv_wh_access_user"),
    )
    for col in ("organization_id", "business_id", "warehouse_id", "user_id"):
        op.create_index(f"ix_inv_warehouse_access_{col}", "inv_warehouse_access", [col])

    op.create_table(
        "inv_stock_balances",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("warehouse_id", sa.String(length=36), sa.ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("location_id", sa.String(length=36), sa.ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("uom_id", sa.String(length=36), sa.ForeignKey("inv_units_of_measure.id", ondelete="SET NULL"), nullable=True),
        sa.Column("on_hand_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("reserved_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("in_transit_in_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("quarantined_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("damaged_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("reorder_level", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("reorder_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("last_movement_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "warehouse_id", "location_id", "product_id", name="uq_inv_balance_biz_wh_loc_prod"),
        sa.CheckConstraint("reserved_qty >= 0", name="chk_inv_bal_reserved_non_neg"),
        sa.CheckConstraint("in_transit_in_qty >= 0", name="chk_inv_bal_transit_non_neg"),
        sa.CheckConstraint("quarantined_qty >= 0", name="chk_inv_bal_quar_non_neg"),
        sa.CheckConstraint("damaged_qty >= 0", name="chk_inv_bal_dmg_non_neg"),
        sa.CheckConstraint("reorder_level >= 0", name="chk_inv_bal_reorder_lvl_non_neg"),
        sa.CheckConstraint("reorder_qty >= 0", name="chk_inv_bal_reorder_qty_non_neg"),
    )
    for col in ("organization_id", "business_id", "warehouse_id", "location_id", "product_id"):
        op.create_index(f"ix_inv_stock_balances_{col}", "inv_stock_balances", [col])
    op.create_index("ix_inv_bal_biz_prod", "inv_stock_balances", ["business_id", "product_id"])

    op.create_table(
        "inv_stock_transfers",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("transfer_number", sa.String(length=64), nullable=False),
        sa.Column("source_warehouse_id", sa.String(length=36), sa.ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("destination_warehouse_id", sa.String(length=36), sa.ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("transfer_date", sa.Date(), nullable=False),
        sa.Column("expected_arrival_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="DRAFT"),
        sa.Column("dispatch_reference", sa.String(length=128), nullable=True),
        sa.Column("receipt_reference", sa.String(length=128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("submitted_by", sa.String(length=64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("dispatched_by", sa.String(length=64), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_by", sa.String(length=64), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "transfer_number", name="uq_inv_transfer_biz_num"),
        sa.CheckConstraint("source_warehouse_id <> destination_warehouse_id", name="chk_inv_transfer_distinct_wh"),
    )
    for col in ("organization_id", "business_id", "source_warehouse_id", "destination_warehouse_id", "status"):
        op.create_index(f"ix_inv_stock_transfers_{col}", "inv_stock_transfers", [col])
    op.create_index("ix_inv_transfers_biz_status", "inv_stock_transfers", ["business_id", "status"])

    op.create_table(
        "inv_stock_transfer_lines",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("transfer_id", sa.String(length=36), sa.ForeignKey("inv_stock_transfers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_location_id", sa.String(length=36), sa.ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("destination_location_id", sa.String(length=36), sa.ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("uom_id", sa.String(length=36), sa.ForeignKey("inv_units_of_measure.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quantity_requested", sa.Numeric(18, 4), nullable=False),
        sa.Column("quantity_dispatched", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("quantity_received", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("quantity_damaged", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("quantity_missing", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("unit_cost", sa.Numeric(18, 4), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.CheckConstraint("quantity_requested > 0", name="chk_inv_tline_req_pos"),
        sa.CheckConstraint("quantity_dispatched >= 0", name="chk_inv_tline_disp_non_neg"),
        sa.CheckConstraint("quantity_received >= 0", name="chk_inv_tline_recv_non_neg"),
        sa.CheckConstraint("quantity_damaged >= 0", name="chk_inv_tline_dmg_non_neg"),
        sa.CheckConstraint("quantity_missing >= 0", name="chk_inv_tline_miss_non_neg"),
    )
    for col in ("transfer_id", "product_id"):
        op.create_index(f"ix_inv_stock_transfer_lines_{col}", "inv_stock_transfer_lines", [col])

    op.create_table(
        "inv_stock_reservations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reservation_number", sa.String(length=64), nullable=False),
        sa.Column("warehouse_id", sa.String(length=36), sa.ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("location_id", sa.String(length=36), sa.ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("uom_id", sa.String(length=36), sa.ForeignKey("inv_units_of_measure.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("consumed_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("source_type", sa.String(length=32), nullable=False, server_default="MANUAL"),
        sa.Column("source_ref", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ACTIVE"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "reservation_number", name="uq_inv_res_biz_num"),
        sa.CheckConstraint("quantity > 0", name="chk_inv_res_qty_pos"),
        sa.CheckConstraint("consumed_qty >= 0", name="chk_inv_res_consumed_non_neg"),
        sa.CheckConstraint("consumed_qty <= quantity", name="chk_inv_res_consumed_le_qty"),
    )
    for col in ("organization_id", "business_id", "warehouse_id", "product_id", "status"):
        op.create_index(f"ix_inv_stock_reservations_{col}", "inv_stock_reservations", [col])

    op.create_table(
        "inv_stock_counts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("count_number", sa.String(length=64), nullable=False),
        sa.Column("warehouse_id", sa.String(length=36), sa.ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("count_type", sa.String(length=16), nullable=False, server_default="CYCLE"),
        sa.Column("count_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="DRAFT"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("submitted_by", sa.String(length=64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "count_number", name="uq_inv_count_biz_num"),
    )
    for col in ("organization_id", "business_id", "warehouse_id", "status"):
        op.create_index(f"ix_inv_stock_counts_{col}", "inv_stock_counts", [col])

    op.create_table(
        "inv_stock_count_lines",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("count_id", sa.String(length=36), sa.ForeignKey("inv_stock_counts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("location_id", sa.String(length=36), sa.ForeignKey("inv_storage_locations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("expected_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("counted_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("variance_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("adjustment_movement_id", sa.String(length=36), sa.ForeignKey("finance_inventory_movements.id", ondelete="SET NULL"), nullable=True),
        sa.UniqueConstraint("count_id", "location_id", "product_id", name="uq_inv_count_line_loc_prod"),
        sa.CheckConstraint("counted_qty IS NULL OR counted_qty >= 0", name="chk_inv_cline_counted_non_neg"),
    )
    for col in ("count_id", "product_id"):
        op.create_index(f"ix_inv_stock_count_lines_{col}", "inv_stock_count_lines", [col])

    op.create_table(
        "inv_valuation_layers",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("warehouse_id", sa.String(length=36), sa.ForeignKey("inv_warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("location_id", sa.String(length=36), sa.ForeignKey("inv_storage_locations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("movement_id", sa.String(length=36), sa.ForeignKey("finance_inventory_movements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("valuation_method", sa.String(length=24), nullable=False, server_default="FIFO"),
        sa.Column("qty_received", sa.Numeric(18, 4), nullable=False),
        sa.Column("qty_remaining", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_cost", sa.Numeric(18, 4), nullable=True),
        sa.Column("layer_value", sa.Numeric(18, 4), nullable=True),
        sa.Column("valuation_date", sa.Date(), nullable=False),
        sa.Column("is_gl_posted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("qty_received > 0", name="chk_inv_val_rec_pos"),
        sa.CheckConstraint("qty_remaining >= 0", name="chk_inv_val_rem_non_neg"),
        sa.CheckConstraint("qty_remaining <= qty_received", name="chk_inv_val_rem_le_rec"),
        sa.CheckConstraint("unit_cost IS NULL OR unit_cost >= 0", name="chk_inv_val_cost_non_neg"),
    )
    for col in ("organization_id", "business_id", "warehouse_id", "product_id", "movement_id", "valuation_date"):
        op.create_index(f"ix_inv_valuation_layers_{col}", "inv_valuation_layers", [col])
    op.create_index(
        "ix_inv_val_biz_wh_prod_date",
        "inv_valuation_layers",
        ["business_id", "warehouse_id", "product_id", "valuation_date"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    for tbl in (
        "inv_valuation_layers",
        "inv_stock_count_lines",
        "inv_stock_counts",
        "inv_stock_reservations",
        "inv_stock_transfer_lines",
        "inv_stock_transfers",
        "inv_stock_balances",
        "inv_warehouse_access",
    ):
        op.drop_table(tbl)

    op.drop_index("ix_finance_inventory_movements_location_id", table_name="finance_inventory_movements")
    op.drop_index("ix_finance_inventory_movements_warehouse_id", table_name="finance_inventory_movements")
    with op.batch_alter_table("finance_inventory_movements") as batch:
        batch.drop_constraint("fk_inv_mov_location_id", type_="foreignkey")
        batch.drop_constraint("fk_inv_mov_warehouse_id", type_="foreignkey")
        batch.drop_column("source_entity_id")
        batch.drop_column("source_entity_type")
        batch.drop_column("uom_code")
        batch.drop_column("location_id")
        batch.drop_column("warehouse_id")

    if dialect == "postgresql":
        for col in ("quantity", "stock_before", "stock_after"):
            op.alter_column(
                "finance_inventory_movements",
                col,
                existing_type=sa.Numeric(18, 4),
                type_=sa.Integer(),
                existing_nullable=False,
                postgresql_using=f"ROUND({col})::integer",
            )
        for col in ("stock_quantity", "reorder_threshold"):
            op.alter_column(
                "inventory",
                col,
                existing_type=sa.Numeric(18, 4),
                type_=sa.Integer(),
                existing_nullable=False,
                postgresql_using=f"ROUND({col})::integer",
            )
    else:
        with op.batch_alter_table("finance_inventory_movements") as batch:
            for col in ("quantity", "stock_before", "stock_after"):
                batch.alter_column(col, existing_type=sa.Numeric(18, 4), type_=sa.Integer(), existing_nullable=False)
        with op.batch_alter_table("inventory") as batch:
            for col in ("stock_quantity", "reorder_threshold"):
                batch.alter_column(col, existing_type=sa.Numeric(18, 4), type_=sa.Integer(), existing_nullable=False)

    for tbl in (
        "inv_storage_locations",
        "inv_warehouses",
        "inv_uom_conversions",
        "inv_units_of_measure",
    ):
        op.drop_table(tbl)
