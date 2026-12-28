"""WP-58O: Replace global products.sku uniqueness with tenant-scoped (business_id, sku).

All 11 foreign keys reference products.id (INTEGER), not products.sku.
This migration is non-destructive and preserves every existing product row.
On PostgreSQL, a partial unique index also prevents duplicate SKUs among legacy
rows where business_id IS NULL.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "057_tenant_scoped_product_sku"
down_revision: str | None = "056_tenant_rls_policies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _unique_constraint_names(bind: sa.engine.Connection, table_name: str) -> set[str]:
    insp = sa.inspect(bind)
    names = {c["name"] for c in insp.get_unique_constraints(table_name) if c.get("name")}
    return names


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    uq_names = _unique_constraint_names(bind, "products")

    if dialect == "sqlite":
        with op.batch_alter_table("products") as batch_op:
            if "products_sku_key" in uq_names:
                batch_op.drop_constraint("products_sku_key", type_="unique")
            if "uq_products_business_sku" not in uq_names:
                batch_op.create_unique_constraint("uq_products_business_sku", ["business_id", "sku"])
        return

    if "products_sku_key" in uq_names:
        op.drop_constraint("products_sku_key", "products", type_="unique")
    if "uq_products_business_sku" not in uq_names:
        op.create_unique_constraint(
            "uq_products_business_sku", "products", ["business_id", "sku"]
        )
    if dialect == "postgresql":
        op.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_products_null_business_sku "
            "ON products (sku) WHERE business_id IS NULL"
        )


def downgrade() -> None:
    """Restore global products_sku_key.

    NOTE: Fails cleanly if two different businesses currently share the same SKU;
    no rows are silently modified or deleted.
    """
    bind = op.get_bind()
    dialect = bind.dialect.name
    uq_names = _unique_constraint_names(bind, "products")

    if dialect == "sqlite":
        with op.batch_alter_table("products") as batch_op:
            if "uq_products_business_sku" in uq_names:
                batch_op.drop_constraint("uq_products_business_sku", type_="unique")
            if "products_sku_key" not in uq_names:
                batch_op.create_unique_constraint("products_sku_key", ["sku"])
        return

    if dialect == "postgresql":
        op.execute("DROP INDEX IF EXISTS uq_products_null_business_sku")
    if "uq_products_business_sku" in uq_names:
        op.drop_constraint("uq_products_business_sku", "products", type_="unique")
    if "products_sku_key" not in uq_names:
        op.create_unique_constraint("products_sku_key", "products", ["sku"])
