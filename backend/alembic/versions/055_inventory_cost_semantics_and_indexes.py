"""WP-50C/50H: Product cost applicability semantics & composite query indexes.

Preserves all historical `products.unit_cost` values strictly untouched
(NULL stays NULL, 0.00 stays 0.00, >0 stays >0).

Revision ID: 055_inventory_cost_semantics_and_indexes
Revises: 054_durable_notifications
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "055_inventory_cost_semantics_and_indexes"
down_revision = "054_durable_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column(
            "cost_applicability",
            sa.String(length=24),
            nullable=False,
            server_default="APPLICABLE",
        ),
    )
    with op.batch_alter_table("products") as batch_op:
        batch_op.create_check_constraint(
            "chk_product_cost_applicability",
            "cost_applicability IN ('APPLICABLE', 'NOT_APPLICABLE')",
        )
    op.create_index(
        "ix_fin_inv_biz_stat_cur_date",
        "finance_invoices",
        ["business_id", "status", "currency", "invoice_date"],
    )
    op.create_index(
        "ix_apv_inst_biz_mod_stat_crt",
        "apv_instances",
        ["business_id", "module", "status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_apv_inst_biz_mod_stat_crt", table_name="apv_instances")
    op.drop_index("ix_fin_inv_biz_stat_cur_date", table_name="finance_invoices")
    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_constraint("chk_product_cost_applicability", type_="check")
    op.drop_column("products", "cost_applicability")
