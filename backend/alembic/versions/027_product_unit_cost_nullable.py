"""Allow NULL in products.unit_cost for unprovided/missing product costs.

Revision ID: 027_product_unit_cost_nullable
Revises: 026_phase1l_live_pilot_hardening
Create Date: 2026-11-19

Alters products.unit_cost to nullable=True so that missing product cost
is explicitly represented as NULL (unknown) rather than fabricated as 0.00.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "027_product_unit_cost_nullable"
down_revision: Union[str, None] = "026_phase1l_live_pilot_hardening"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "products",
        "unit_cost",
        existing_type=sa.Numeric(precision=12, scale=2),
        nullable=True,
    )


def downgrade() -> None:
    # Set existing NULLs to 0 before setting NOT NULL to avoid violation on rollback
    op.execute("UPDATE products SET unit_cost = 0.00 WHERE unit_cost IS NULL;")
    op.alter_column(
        "products",
        "unit_cost",
        existing_type=sa.Numeric(precision=12, scale=2),
        nullable=False,
    )
