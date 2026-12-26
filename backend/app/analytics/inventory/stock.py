"""Deterministic inventory stock valuation and replenishment threshold analytics.

WP-50C: Enforces explicit 4-state unit cost semantics (`KNOWN_COST`,
`EXPLICIT_ZERO_COST`, `UNKNOWN_COST`, `NOT_APPLICABLE`) with zero null-to-zero
coercion and preserves fractional `NUMERIC(18,4)` stock quantities from Migration 049.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.core.models import BreakdownItem, BreakdownResult
from app.analytics.inventory.cost_semantics import (
    CostStatus,
    compute_line_valuation,
)
from app.models.inventory import Inventory
from app.models.product import Product


class StockStatusItem(BaseModel):
    """Inventory status detail for a product."""
    product_id: int
    sku: str
    name: str
    category: str
    warehouse_location: str
    stock_quantity: Decimal
    reorder_threshold: Decimal
    unit_cost: Decimal | None = None
    stock_value: Decimal | None = None
    cost_status: str = CostStatus.UNKNOWN_COST.value
    status: str  # in_stock, low_stock, out_of_stock


class InventoryOverviewResult(BaseModel):
    """Aggregate stock health scorecard with honest partial/unknown cost disclosures."""
    total_skus: int
    total_physical_units: Decimal
    total_inventory_valuation: Decimal | None = None
    valuation_complete: bool = True
    known_cost_sku_count: int = 0
    explicit_zero_cost_sku_count: int = 0
    unknown_cost_sku_count: int = 0
    unknown_cost_units: Decimal = Decimal("0.0000")
    not_applicable_sku_count: int = 0
    out_of_stock_count: int
    low_stock_count: int
    adequate_stock_count: int
    warehouse_breakdown: BreakdownResult
    low_stock_items: list[StockStatusItem]
    warnings: list[str] = Field(default_factory=list)


class InventoryStockAnalyzer:
    """Calculates physical stock metrics, monetary valuations, and replenishment alerts."""

    @classmethod
    def evaluate(
        cls,
        session: Session,
        warehouse: str | None = None,
        category: str | None = None,
        business_id: str | None = None,
        currency: str | None = None,
    ) -> InventoryOverviewResult:
        """
        Evaluate current inventory snapshot across all active products.

        Preserves Migration 027 / WP-50C semantics:
        - `UNKNOWN_COST` (`unit_cost IS NULL`) is NEVER silently converted to 0.00.
        - `EXPLICIT_ZERO_COST` (`unit_cost == 0.00`) is counted as costed at 0.00.
        - `NOT_APPLICABLE` items are excluded from valuation totals and warnings.
        - `total_inventory_valuation` is `None` when applicable stocked SKUs exist
          but ALL of them have unknown cost.
        """
        if not business_id:
            raise ValueError("InventoryStockAnalyzer requires non-empty business_id for database query execution")

        stmt = (
            select(
                Product.id.label("product_id"),
                Product.sku.label("sku"),
                Product.name.label("name"),
                Product.category.label("category"),
                Product.unit_cost.label("unit_cost"),
                Product.cost_applicability.label("cost_applicability"),
                Inventory.stock_quantity.label("stock_quantity"),
                Inventory.reorder_threshold.label("reorder_threshold"),
                Inventory.warehouse_location.label("warehouse_location"),
            )
            .join(Inventory, Product.id == Inventory.product_id)
            .where(Product.active.is_(True))
        )

        if business_id:
            stmt = stmt.where(Product.business_id == business_id, Inventory.business_id == business_id)
        if warehouse:
            stmt = stmt.where(Inventory.warehouse_location == warehouse)
        if category:
            stmt = stmt.where(Product.category == category)

        rows = session.execute(stmt).all()

        total_skus = len(rows)
        total_units = Decimal("0.0000")
        known_val = Decimal("0.00")
        has_any_valued_item = False
        known_sku_c = 0
        explicit_zero_sku_c = 0
        unknown_sku_c = 0
        unknown_units = Decimal("0.0000")
        na_sku_c = 0
        oos_c = 0
        low_c = 0
        adeq_c = 0
        warehouse_map: dict[str, dict[str, Any]] = {}
        low_stock_list: list[StockStatusItem] = []

        for r in rows:
            qty = Decimal(str(r.stock_quantity))
            thresh = Decimal(str(r.reorder_threshold))
            c_status, cost_q2, item_val = compute_line_valuation(
                qty,
                r.unit_cost,
                getattr(r, "cost_applicability", None),
                product_name=r.name,
                quantize_to=Decimal("0.01"),
            )
            if c_status == CostStatus.KNOWN_COST:
                known_sku_c += 1
                has_any_valued_item = True
                if item_val is not None:
                    known_val += item_val
            elif c_status == CostStatus.EXPLICIT_ZERO_COST:
                explicit_zero_sku_c += 1
                has_any_valued_item = True
            elif c_status == CostStatus.NOT_APPLICABLE:
                na_sku_c += 1
            else:
                unknown_sku_c += 1
                if qty > 0:
                    unknown_units += qty

            total_units += qty

            if qty == 0:
                status = "out_of_stock"
                oos_c += 1
            elif qty <= thresh:
                status = "low_stock"
                low_c += 1
            else:
                status = "in_stock"
                adeq_c += 1

            item = StockStatusItem(
                product_id=r.product_id,
                sku=r.sku,
                name=r.name,
                category=r.category,
                warehouse_location=r.warehouse_location,
                stock_quantity=qty,
                reorder_threshold=thresh,
                unit_cost=cost_q2,
                stock_value=item_val,
                cost_status=c_status.value,
                status=status,
            )

            if status in ("out_of_stock", "low_stock"):
                low_stock_list.append(item)

            wh = r.warehouse_location
            if wh not in warehouse_map:
                warehouse_map[wh] = {
                    "units": Decimal("0.0000"),
                    "val": Decimal("0.00"),
                    "count": 0,
                    "unknown_cost_skus": 0,
                    "unknown_cost_units": Decimal("0.0000"),
                    "has_valued": False,
                }
            warehouse_map[wh]["units"] += qty
            warehouse_map[wh]["count"] += 1
            if c_status in (CostStatus.KNOWN_COST, CostStatus.EXPLICIT_ZERO_COST):
                warehouse_map[wh]["has_valued"] = True
                if item_val is not None:
                    warehouse_map[wh]["val"] += item_val
            elif c_status == CostStatus.UNKNOWN_COST:
                warehouse_map[wh]["unknown_cost_skus"] += 1
                if qty > 0:
                    warehouse_map[wh]["unknown_cost_units"] += qty

        low_stock_list.sort(key=lambda x: (x.stock_quantity, x.reorder_threshold))

        total_val_out: Decimal | None
        if total_skus == 0:
            total_val_out = Decimal("0.00")
        elif has_any_valued_item:
            total_val_out = known_val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            # All applicable SKUs have UNKNOWN_COST or NOT_APPLICABLE — do NOT fabricate 0.00 valuation
            total_val_out = None

        valuation_complete = unknown_sku_c == 0
        warnings: list[str] = []
        if unknown_sku_c > 0:
            warnings.append(
                f"Incomplete inventory valuation: {unknown_sku_c} SKU(s) "
                f"({unknown_units.quantize(Decimal('0.0001'))} units) have UNKNOWN_COST "
                "(NULL or ambiguous uncataloged 0.00 unit_cost) "
                "and are excluded from valuation rather than treated as zero."
            )
        if explicit_zero_sku_c > 0:
            warnings.append(
                f"{explicit_zero_sku_c} SKU(s) carry EXPLICIT_ZERO_COST (0.00) and are included at confirmed zero value."
            )

        cur_prefix = f"{currency.strip().upper()} " if currency and currency.strip() else ""
        wh_items: list[BreakdownItem] = []
        for wh, data in warehouse_map.items():
            wh_val = data["val"]
            denom = total_val_out if total_val_out is not None and total_val_out > 0 else None
            pct = round(float((wh_val / denom) * Decimal("100.0")), 2) if (denom and data["has_valued"]) else 0.0
            formatted = f"{cur_prefix}{wh_val:,.2f}" if data["has_valued"] else "UNCOSTED"
            wh_items.append(
                BreakdownItem(
                    key=wh,
                    label=wh,
                    value=wh_val if data["has_valued"] else Decimal("0.00"),
                    formatted_value=formatted,
                    percentage_of_total=pct,
                    count=data["count"],
                    metadata={
                        "units": str(data["units"]),
                        "valuation_complete": data["unknown_cost_skus"] == 0,
                        "unvalued": not data["has_valued"],
                        "unknown_cost_skus": data["unknown_cost_skus"],
                        "unknown_cost_units": str(data["unknown_cost_units"]),
                    },
                )
            )

        wh_items.sort(key=lambda x: x.value, reverse=True)
        wh_breakdown = BreakdownResult(
            dimension="warehouse_location",
            metric="valuation",
            total_value=total_val_out if total_val_out is not None else Decimal("0.00"),
            items=wh_items,
        )

        return InventoryOverviewResult(
            total_skus=total_skus,
            total_physical_units=total_units,
            total_inventory_valuation=total_val_out,
            valuation_complete=valuation_complete,
            known_cost_sku_count=known_sku_c,
            explicit_zero_cost_sku_count=explicit_zero_sku_c,
            unknown_cost_sku_count=unknown_sku_c,
            unknown_cost_units=unknown_units,
            not_applicable_sku_count=na_sku_c,
            out_of_stock_count=oos_c,
            low_stock_count=low_c,
            adequate_stock_count=adeq_c,
            warehouse_breakdown=wh_breakdown,
            low_stock_items=low_stock_list,
            warnings=warnings,
        )
