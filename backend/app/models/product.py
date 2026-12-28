"""Product ORM model for retail business domain."""

from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import Boolean, CheckConstraint, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.sale_item import SaleItem
    from app.models.inventory import Inventory


class Product(Base, TimestampMixin):
    """
    Represents an item or merchandise SKU offered by the business.
    
    Financial figures (unit_cost, selling_price) use fixed-point Decimal
    to prevent floating-point inaccuracies.
    """

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    business_id: Mapped[str | None] = mapped_column(
        String(36), index=True, nullable=True, doc="Tenant business ownership"
    )
    sku: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="Stock Keeping Unit code (unique per business)"
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    subcategory: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(12, 2), nullable=True, default=None, doc="Cost of Goods Sold (COGS) per unit (None if unknown/unprovided)"
    )
    cost_applicability: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="APPLICABLE",
        server_default="APPLICABLE",
        doc="APPLICABLE for costed/inventoriable items, NOT_APPLICABLE for non-stock/virtual items",
    )
    selling_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, doc="Base retail catalog selling price"
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)

    # Relationships
    sale_items: Mapped[List["SaleItem"]] = relationship(
        "SaleItem", back_populates="product", lazy="selectin"
    )
    inventory: Mapped[Optional["Inventory"]] = relationship(
        "Inventory", back_populates="product", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint("unit_cost >= 0", name="chk_product_unit_cost_non_negative"),
        CheckConstraint("selling_price >= 0", name="chk_product_selling_price_non_negative"),
        CheckConstraint(
            "cost_applicability IN ('APPLICABLE', 'NOT_APPLICABLE')",
            name="chk_product_cost_applicability",
        ),
        UniqueConstraint("business_id", "sku", name="uq_products_business_sku"),
        Index("ix_products_category_active", "category", "active"),
    )

    def __repr__(self) -> str:
        return f"<Product(id={self.id}, sku='{self.sku}', name='{self.name}', price={self.selling_price})>"
