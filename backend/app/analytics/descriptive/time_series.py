"""Deterministic time-series aggregation and temporal trend analysis."""

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.analytics.core.context import AnalysisContext
from app.analytics.core.models import (
    TimeSeriesPoint,
    TimeSeriesResult,
)
from app.analytics.core.types import PeriodGranularity
from app.analytics.inventory.cost_semantics import CostStatus, classify_unit_cost
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem


class TimeSeriesAnalyzer:
    """Aggregates business metrics across chronological intervals."""

    @classmethod
    def evaluate(
        cls,
        session: Session,
        context: AnalysisContext,
        metric: str = "revenue",
    ) -> TimeSeriesResult:
        """
        Aggregate transaction data into chronological buckets:
        daily, weekly, monthly, or quarterly.
        """
        if not context or not context.business_id:
            raise ValueError("AnalysisContext requires non-empty business_id for database query execution")

        # Fetch relevant sales records with line items and product costs
        stmt = (
            select(
                Sale.id.label("sale_id"),
                Sale.transaction_date.label("transaction_date"),
                Sale.status.label("status"),
                SaleItem.quantity.label("quantity"),
                SaleItem.line_total.label("line_total"),
                Product.unit_cost.label("unit_cost"),
                Product.cost_applicability.label("cost_applicability"),
                Product.name.label("product_name"),
            )
            .join(SaleItem, Sale.id == SaleItem.sale_id)
            .join(Product, SaleItem.product_id == Product.id)
            .where(Sale.status.in_(context.statuses if context.statuses else ["completed", "shipped"]))
        )

        clauses = []
        if context.business_id:
            clauses.append(Sale.business_id == context.business_id)
        if context.date_from:
            clauses.append(Sale.transaction_date >= context.date_from)
        if context.date_to:
            clauses.append(Sale.transaction_date <= context.date_to)
        if context.product_ids:
            clauses.append(SaleItem.product_id.in_(context.product_ids))
        if context.categories:
            clauses.append(Product.category.in_(context.categories))
        if context.subcategories:
            clauses.append(Product.subcategory.in_(context.subcategories))
        if context.customer_ids:
            clauses.append(Sale.customer_id.in_(context.customer_ids))
        if clauses:
            stmt = stmt.where(and_(*clauses))

        rows = session.execute(stmt).all()

        is_order_fallback = False
        unknown_cost_items = 0
        if not rows:
            # Deterministic order-level fallback:
            # If line-item rows do not exist, but the metric is revenue/orders/sales
            # and no product-level filters are specified, aggregate directly from `sales` table.
            # Preserve strict tenant isolation via Sale.business_id == context.business_id.
            # Note: For profit, COGS is required so we do NOT invent profit points.
            metric_lower = metric.lower()
            if (
                metric_lower in ("revenue", "orders", "order_count", "sales")
                and not context.product_ids
                and not context.categories
                and not context.subcategories
            ):
                order_stmt = (
                    select(
                        Sale.id.label("sale_id"),
                        Sale.transaction_date.label("transaction_date"),
                        Sale.status.label("status"),
                        (Sale.subtotal - Sale.discount_amount).label("net_revenue"),
                    )
                    .where(Sale.status.in_(context.statuses if context.statuses else ["completed", "shipped"]))
                )
                order_clauses = []
                if context.business_id:
                    order_clauses.append(Sale.business_id == context.business_id)
                if context.date_from:
                    order_clauses.append(Sale.transaction_date >= context.date_from)
                if context.date_to:
                    order_clauses.append(Sale.transaction_date <= context.date_to)
                if context.customer_ids:
                    order_clauses.append(Sale.customer_id.in_(context.customer_ids))
                if order_clauses:
                    order_stmt = order_stmt.where(and_(*order_clauses))

                order_rows = session.execute(order_stmt).all()
                if order_rows:
                    is_order_fallback = True
                    data = []
                    for r in order_rows:
                        tx: datetime = r.transaction_date
                        if tx.tzinfo is None:
                            tx = tx.replace(tzinfo=UTC)
                        rev = float(Decimal(str(r.net_revenue)))
                        data.append(
                            {
                                "sale_id": r.sale_id,
                                "date": tx,
                                "revenue": rev,
                                "units": 0,
                                "cogs": 0.0,
                                "profit": 0.0,
                                "has_cost": True,
                            }
                        )
                else:
                    return TimeSeriesResult(
                        metric=metric,
                        granularity=context.granularity,
                        points=[],
                        total=Decimal("0.00"),
                        average=Decimal("0.00"),
                    )
            else:
                return TimeSeriesResult(
                    metric=metric,
                    granularity=context.granularity,
                    points=[],
                    total=Decimal("0.00"),
                    average=Decimal("0.00"),
                )
        else:
            data = []
            for r in rows:
                tx: datetime = r.transaction_date
                if tx.tzinfo is None:
                    tx = tx.replace(tzinfo=UTC)
                rev = float(Decimal(str(r.line_total)))
                qty = int(r.quantity)
                c_status = classify_unit_cost(
                    r.unit_cost,
                    r.cost_applicability,
                    product_name=r.product_name,
                )
                has_cost = c_status in (CostStatus.KNOWN_COST, CostStatus.EXPLICIT_ZERO_COST)
                if not has_cost and c_status == CostStatus.UNKNOWN_COST:
                    unknown_cost_items += 1
                # WP-50R: Never coerce UNKNOWN_COST (NULL or ambiguous uncataloged 0.00) to zero.
                cost = float(Decimal(str(r.unit_cost))) * qty if has_cost and r.unit_cost is not None else None
                profit = (rev - cost) if cost is not None else None

                data.append(
                    {
                        "sale_id": r.sale_id,
                        "date": tx,
                        "revenue": rev,
                        "units": qty,
                        "cogs": cost,
                        "profit": profit,
                        "has_cost": has_cost,
                    }
                )

        df = pd.DataFrame(data)
        df["date"] = pd.to_datetime(df["date"], utc=True)
        df = df.sort_values("date")

        # Map PeriodGranularity to pandas period key
        gran = context.granularity
        if gran == PeriodGranularity.DAILY:
            df["period_key"] = df["date"].dt.strftime("%Y-%m-%d")
        elif gran == PeriodGranularity.WEEKLY:
            df["period_key"] = df["date"].dt.strftime("%Y-W%U")
        elif gran == PeriodGranularity.QUARTERLY:
            df["period_key"] = df["date"].dt.to_period("Q").astype(str)
        else:  # MONTHLY default
            df["period_key"] = df["date"].dt.strftime("%Y-%m")

        grouped = df.groupby("period_key")

        points: list[TimeSeriesPoint] = []
        metric_key = metric.lower()
        prior_val: float | None = None
        running_total = Decimal("0.00")
        valued_points = 0
        min_val: Decimal | None = None
        max_val: Decimal | None = None

        for period_key, group in grouped:
            orders = group["sale_id"].nunique()
            units = int(group["units"].sum())
            rev = round(group["revenue"].sum(), 2)
            bucket_complete = bool(group["has_cost"].all())
            profit = round(group["profit"].dropna().sum(), 2) if bucket_complete else None
            cogs = round(group["cogs"].dropna().sum(), 2) if bucket_complete else None

            if metric_key in ("profit", "gross_profit"):
                active_val: Decimal | None = Decimal(str(profit)) if profit is not None else None
                secondary_val: Decimal | None = Decimal(str(cogs)) if cogs is not None else None
            elif metric_key in ("units", "units_sold"):
                active_val = Decimal(str(units))
                secondary_val = Decimal(str(rev))
            elif metric_key in ("orders", "order_count"):
                active_val = Decimal(str(orders))
                secondary_val = Decimal(str(rev))
            else:  # default revenue
                active_val = Decimal(str(rev))
                secondary_val = Decimal(str(profit)) if profit is not None else None

            growth: float | None = None
            if active_val is not None:
                f_val = float(active_val)
                if prior_val is not None:
                    if prior_val != 0.0:
                        growth = round(((f_val - prior_val) / abs(prior_val)) * 100.0, 2)
                    elif f_val == 0.0:
                        growth = 0.0
                    else:
                        growth = None
                prior_val = f_val

                running_total += active_val
                valued_points += 1
                if min_val is None or active_val < min_val:
                    min_val = active_val
                if max_val is None or active_val > max_val:
                    max_val = active_val
            else:
                prior_val = None

            p_start = group["date"].min().isoformat()
            p_end = group["date"].max().isoformat()

            points.append(
                TimeSeriesPoint(
                    period_start=p_start,
                    period_end=p_end,
                    period_label=str(period_key),
                    value=active_val,
                    secondary_value=secondary_val,
                    orders=orders,
                    units=units,
                    growth_rate=growth,
                    valuation_complete=bucket_complete,
                )
            )

        avg_val = (
            (running_total / Decimal(valued_points)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if valued_points
            else Decimal("0.00")
        )
        warnings: list[str] = []
        if unknown_cost_items > 0:
            warnings.append(
                f"{unknown_cost_items} line item(s) have UNKNOWN_COST (NULL or ambiguous uncataloged 0.00); "
                "affected COGS/profit values are withheld instead of coerced to zero."
            )

        return TimeSeriesResult(
            metric=metric,
            granularity=context.granularity,
            points=points,
            total=running_total,
            average=avg_val,
            min_value=min_val,
            max_value=max_val,
            is_order_level_fallback=is_order_fallback,
            valuation_complete=unknown_cost_items == 0,
            unknown_cost_item_count=unknown_cost_items,
            warnings=warnings,
        )

