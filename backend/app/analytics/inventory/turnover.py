"""Deterministic inventory turnover ratio and Days Sales of Inventory (DSI) analytics."""

from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.core.context import AnalysisContext
from app.analytics.inventory.cost_semantics import CostStatus, compute_line_valuation
from app.analytics.metrics.financial import FinancialMetricsCalculator
from app.models.inventory import Inventory
from app.models.product import Product


class InventoryTurnoverResult(BaseModel):
    """Inventory turnover and Days Sales of Inventory (DSI) analysis."""
    period_cogs: Decimal | None = None
    inventory_valuation: Decimal | None = None
    valuation_complete: bool = True
    unknown_cost_sku_count: int = 0
    explicit_zero_cost_sku_count: int = 0
    not_applicable_sku_count: int = 0
    turnover_ratio: float | None = Field(
        default=None,
        description="Turnover = COGS / Inventory Valuation. Undefined if valuation is incomplete, null, or zero."
    )
    days_in_period: float
    days_sales_of_inventory: float | None = Field(
        default=None,
        description="DSI = (Inventory Valuation / COGS) * Days. Undefined if valuation is incomplete or COGS is zero."
    )
    warnings: list[str] = Field(default_factory=list)
    interpretation: str
    assumptions_and_limitations: list[str]


class InventoryTurnoverCalculator:
    """Computes inventory turnover ratio with explicit cost completeness checks."""

    @classmethod
    def evaluate(
        cls, session: Session, context: AnalysisContext
    ) -> InventoryTurnoverResult:
        if not context or not context.business_id:
            raise ValueError("AnalysisContext requires non-empty business_id for database query execution")

        days = 365.0
        if context.date_from and context.date_to:
            diff = (context.date_to - context.date_from).total_seconds() / 86400.0
            days = max(diff, 1.0)

        u_agg = FinancialMetricsCalculator.compute_units_and_cogs(session, context)
        cogs = u_agg["cogs"]

        inv_stmt = (
            select(
                Product.name,
                Product.unit_cost,
                Product.cost_applicability,
                Inventory.stock_quantity,
            )
            .join(Inventory, Inventory.product_id == Product.id)
            .where(
                Inventory.business_id == context.business_id,
                Product.business_id == context.business_id,
            )
        )
        if context.categories:
            inv_stmt = inv_stmt.where(Product.category.in_(context.categories))

        rows = session.execute(inv_stmt).all()
        known_val = Decimal("0.00")
        has_valued = False
        unknown_skus = 0
        explicit_zero_skus = 0
        na_skus = 0
        for prod_name, unit_cost, cost_app, qty in rows:
            c_status, _, line_val = compute_line_valuation(
                qty, unit_cost, cost_app, product_name=prod_name, quantize_to=Decimal("0.01")
            )
            if c_status == CostStatus.KNOWN_COST:
                has_valued = True
                if line_val is not None:
                    known_val += line_val
            elif c_status == CostStatus.EXPLICIT_ZERO_COST:
                explicit_zero_skus += 1
                has_valued = True
            elif c_status == CostStatus.NOT_APPLICABLE:
                na_skus += 1
            else:
                unknown_skus += 1

        valuation_complete = unknown_skus == 0
        inv_val: Decimal | None
        if not rows:
            inv_val = Decimal("0.00")
        elif has_valued:
            inv_val = known_val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            inv_val = None

        warnings: list[str] = []
        if unknown_skus > 0:
            warnings.append(
                f"{unknown_skus} inventory SKU(s) have UNKNOWN_COST (NULL unit_cost); "
                "turnover and DSI are withheld to prevent distorted ratios."
            )

        turnover: float | None = None
        dsi: float | None = None

        if valuation_complete and cogs is not None and inv_val is not None and inv_val > 0:
            turnover = round(float(cogs / inv_val), 3)

        if valuation_complete and cogs is not None and cogs > 0 and inv_val is not None:
            dsi = round(float((inv_val / cogs) * Decimal(str(days))), 1)

        interp = (
            f"The business turned over its inventory approximately {turnover:.2f} times during the "
            f"{int(days)}-day period, taking an estimated {dsi:.1f} days to sell current inventory on hand."
            if (turnover is not None and dsi is not None)
            else "Turnover ratio or DSI could not be computed due to incomplete/missing product costs or zero inventory valuation."
        )

        return InventoryTurnoverResult(
            period_cogs=cogs,
            inventory_valuation=inv_val,
            valuation_complete=valuation_complete,
            unknown_cost_sku_count=unknown_skus,
            explicit_zero_cost_sku_count=explicit_zero_skus,
            not_applicable_sku_count=na_skus,
            turnover_ratio=turnover,
            days_in_period=days,
            days_sales_of_inventory=dsi,
            warnings=warnings,
            interpretation=interp,
            assumptions_and_limitations=[
                "Uses point-in-time inventory stock levels as a proxy for average inventory over the period.",
                "Actual periodic opening and closing inventory history is not recorded in the Phase 2 schema.",
                "COGS calculations assume static catalog product unit_cost.",
                "NULL unit_cost rows are never coerced to zero (Migration 027 / WP-50C).",
            ],
        )
