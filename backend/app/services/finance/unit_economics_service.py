"""Break-Even & Business Economics Engine (Phase 4C).

Performs contribution margin analysis, fixed vs variable cost segregation, break-even
modeling, and revenue/customer/product concentration analysis.

Strict Migration 027 Safeguard:
If product cost is missing (unit_cost IS NULL), product-level gross margin and unit contribution
are strictly held as DATA_UNAVAILABLE. Cost values are never fabricated or defaulted to zero.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.inventory.cost_semantics import CostStatus, classify_unit_cost
from app.models.customer import Customer
from app.models.finance.receivables import Invoice, InvoiceLine
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.financial_statement_service import FinancialStatementService


@dataclass
class ProductEconomicsItem:
    product_id: int
    product_name: str
    sku: Optional[str]
    units_sold: Decimal
    total_revenue: Decimal
    average_selling_price: Decimal
    unit_cost: Optional[Decimal]
    total_cogs: Optional[Decimal]
    gross_profit: Optional[Decimal]
    gross_margin: Optional[Decimal]
    cost_status: str  # VERIFIED, DATA_UNAVAILABLE (Migration 027)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "product_id": self.product_id,
            "product_name": self.product_name,
            "sku": self.sku,
            "units_sold": str(self.units_sold),
            "total_revenue": str(self.total_revenue),
            "average_selling_price": str(self.average_selling_price),
            "unit_cost": str(self.unit_cost) if self.unit_cost is not None else None,
            "total_cogs": str(self.total_cogs) if self.total_cogs is not None else None,
            "gross_profit": str(self.gross_profit) if self.gross_profit is not None else None,
            "gross_margin": str(self.gross_margin) if self.gross_margin is not None else None,
            "cost_status": self.cost_status,
        }


@dataclass
class ConcentrationMetric:
    name: str
    top_5_share_pct: Decimal
    top_10_share_pct: Decimal
    herfindahl_index: Decimal  # HHI 0 - 10,000
    risk_assessment: str  # LOW, MODERATE, HIGH_CONCENTRATION

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "top_5_share_pct": str(self.top_5_share_pct),
            "top_10_share_pct": str(self.top_10_share_pct),
            "herfindahl_index": str(self.herfindahl_index),
            "risk_assessment": self.risk_assessment,
        }


@dataclass
class UnitEconomicsReport:
    business_id: str
    period_start: date
    period_end: date
    total_revenue: Decimal
    variable_costs: Decimal
    fixed_costs: Decimal
    contribution_margin: Decimal
    contribution_margin_ratio: Decimal
    break_even_revenue: Decimal
    margin_of_safety_revenue: Decimal
    margin_of_safety_percent: Decimal
    product_economics: List[ProductEconomicsItem]
    customer_concentration: ConcentrationMetric
    product_concentration: ConcentrationMetric
    data_sufficiency: str
    missing_cost_warning: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "business_id": self.business_id,
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "total_revenue": str(self.total_revenue),
            "variable_costs": str(self.variable_costs),
            "fixed_costs": str(self.fixed_costs),
            "contribution_margin": str(self.contribution_margin),
            "contribution_margin_ratio": str(self.contribution_margin_ratio),
            "break_even_revenue": str(self.break_even_revenue),
            "margin_of_safety_revenue": str(self.margin_of_safety_revenue),
            "margin_of_safety_percent": str(self.margin_of_safety_percent),
            "product_economics": [p.to_dict() for p in self.product_economics],
            "customer_concentration": self.customer_concentration.to_dict(),
            "product_concentration": self.product_concentration.to_dict(),
            "data_sufficiency": self.data_sufficiency,
            "missing_cost_warning": self.missing_cost_warning,
        }


class UnitEconomicsService:
    """Service computing break-even dynamics, contribution margins, and business concentration."""

    @classmethod
    def compute_unit_economics(
        cls,
        db: Session,
        business_id: str,
        start_date: date,
        end_date: date,
    ) -> UnitEconomicsReport:
        """Calculate business economics with strict missing-cost gate."""
        # 1. Fetch Income Statement for period totals
        pnl = FinancialStatementService.generate_income_statement(
            db=db, business_id=business_id, start_date=start_date, end_date=end_date
        )

        p_data = FinancialIntelligenceService.parse_pnl_summary(pnl)
        total_rev = p_data["net_revenue"]
        total_cogs = p_data["cogs"]
        total_opex = p_data["total_operating_expenses"]

        # Segregate fixed vs variable costs
        # Variable costs = COGS + variable selling/freight/commissions (default: COGS)
        variable_costs = total_cogs
        # Fixed costs = Total OPEX (salaries, rent, utilities, depreciation)
        fixed_costs = total_opex

        # Contribution Margin = Revenue - Variable Costs
        cm = total_rev - variable_costs
        cm_ratio = FinancialIntelligenceService.safe_divide(cm, total_rev, Decimal("0.0000")) or Decimal("0.0000")

        # Break-Even Revenue = Fixed Costs / CM Ratio
        if cm_ratio > Decimal("0.0000"):
            be_revenue = fixed_costs / cm_ratio
        else:
            be_revenue = Decimal("0.0000")

        # Margin of Safety = (Total Revenue - Break-Even Revenue)
        mos_revenue = total_rev - be_revenue
        mos_pct = FinancialIntelligenceService.safe_divide(mos_revenue, total_rev, Decimal("0.0000")) or Decimal("0.0000")

        # 2. Product-level profitability analysis
        # Query sales items in period joined with Product
        start_dt = datetime.combine(start_date, datetime.min.time())
        end_dt = datetime.combine(end_date, datetime.max.time())
        prod_rows = db.execute(
            select(
                Product.id,
                Product.name,
                Product.sku,
                Product.unit_cost,
                Product.cost_applicability,
                func.sum(SaleItem.quantity).label("units_sold"),
                func.sum(SaleItem.line_total).label("sales_val"),
            )
            .join(Sale, SaleItem.sale_id == Sale.id)
            .join(Product, SaleItem.product_id == Product.id)
            .where(
                Sale.business_id == business_id,
                Sale.transaction_date >= start_dt,
                Sale.transaction_date <= end_dt,
            )
            .group_by(Product.id, Product.name, Product.sku, Product.unit_cost, Product.cost_applicability)
        ).all()

        product_items: List[ProductEconomicsItem] = []
        has_missing_costs = False

        for r in prod_rows:
            p_id, p_name, p_sku, p_unit_cost, p_cost_app, u_sold, s_val = r
            units = Decimal(str(u_sold or 0))
            rev_val = Decimal(str(s_val or 0))
            asp = FinancialIntelligenceService.safe_divide(rev_val, units, Decimal("0.0000")) or Decimal("0.0000")
            c_status = classify_unit_cost(p_unit_cost, p_cost_app, product_name=p_name)

            if c_status == CostStatus.UNKNOWN_COST:
                # Migration 027 / WP-50S Safeguard: NULL or legacy Uncataloged Product 0.00
                has_missing_costs = True
                product_items.append(ProductEconomicsItem(
                    product_id=p_id,
                    product_name=p_name,
                    sku=p_sku,
                    units_sold=units,
                    total_revenue=rev_val,
                    average_selling_price=asp,
                    unit_cost=None,
                    total_cogs=None,
                    gross_profit=None,
                    gross_margin=None,
                    cost_status="DATA_UNAVAILABLE",
                ))
            elif c_status == CostStatus.NOT_APPLICABLE:
                product_items.append(ProductEconomicsItem(
                    product_id=p_id,
                    product_name=p_name,
                    sku=p_sku,
                    units_sold=units,
                    total_revenue=rev_val,
                    average_selling_price=asp,
                    unit_cost=None,
                    total_cogs=None,
                    gross_profit=None,
                    gross_margin=None,
                    cost_status="NOT_APPLICABLE",
                ))
            else:
                unit_c = Decimal(str(p_unit_cost))
                tot_c = unit_c * units
                gp = rev_val - tot_c
                gm = FinancialIntelligenceService.safe_divide(gp, rev_val, Decimal("0.0000"))
                product_items.append(ProductEconomicsItem(
                    product_id=p_id,
                    product_name=p_name,
                    sku=p_sku,
                    units_sold=units,
                    total_revenue=rev_val,
                    average_selling_price=asp,
                    unit_cost=unit_c,
                    total_cogs=tot_c,
                    gross_profit=gp,
                    gross_margin=gm,
                    cost_status="EXPLICIT_ZERO_COST" if c_status == CostStatus.EXPLICIT_ZERO_COST else "VERIFIED",
                ))

        # 3. Product Concentration
        sorted_prods = sorted(product_items, key=lambda p: p.total_revenue, reverse=True)
        tot_prod_rev = sum((p.total_revenue for p in sorted_prods), Decimal("0.0000"))
        top_5_prod = sum((p.total_revenue for p in sorted_prods[:5]), Decimal("0.0000"))
        top_10_prod = sum((p.total_revenue for p in sorted_prods[:10]), Decimal("0.0000"))

        top_5_prod_pct = FinancialIntelligenceService.safe_divide(top_5_prod, tot_prod_rev, Decimal("0.0000")) or Decimal("0.0000")
        top_10_prod_pct = FinancialIntelligenceService.safe_divide(top_10_prod, tot_prod_rev, Decimal("0.0000")) or Decimal("0.0000")

        # HHI index = sum of squared market shares (in %: 0 to 10,000)
        prod_hhi = Decimal("0.0000")
        if tot_prod_rev > Decimal("0.0000"):
            for p in sorted_prods:
                share_pct = (p.total_revenue / tot_prod_rev) * Decimal("100.0000")
                prod_hhi += share_pct * share_pct

        prod_conc = ConcentrationMetric(
            name="Product Revenue Concentration",
            top_5_share_pct=top_5_prod_pct,
            top_10_share_pct=top_10_prod_pct,
            herfindahl_index=Decimal(str(round(float(prod_hhi), 2))),
            risk_assessment="HIGH_CONCENTRATION" if top_5_prod_pct > Decimal("0.6000") else ("MODERATE" if top_5_prod_pct > Decimal("0.4000") else "LOW"),
        )

        # 4. Customer Concentration from Invoices & Sales
        cust_rows = db.execute(
            select(
                Invoice.customer_id,
                func.sum(Invoice.total_amount).label("cust_rev"),
            )
            .where(
                Invoice.business_id == business_id,
                Invoice.invoice_date >= start_date,
                Invoice.invoice_date <= end_date,
            )
            .group_by(Invoice.customer_id)
        ).all()

        cust_sales: List[Decimal] = [Decimal(str(r[1] or 0)) for r in cust_rows]
        sorted_custs = sorted(cust_sales, reverse=True)
        tot_cust_rev = sum(sorted_custs, Decimal("0.0000"))
        top_5_cust = sum(sorted_custs[:5], Decimal("0.0000"))
        top_10_cust = sum(sorted_custs[:10], Decimal("0.0000"))

        top_5_cust_pct = FinancialIntelligenceService.safe_divide(top_5_cust, tot_cust_rev, Decimal("0.0000")) or Decimal("0.0000")
        top_10_cust_pct = FinancialIntelligenceService.safe_divide(top_10_cust, tot_cust_rev, Decimal("0.0000")) or Decimal("0.0000")

        cust_hhi = Decimal("0.0000")
        if tot_cust_rev > Decimal("0.0000"):
            for s in sorted_custs:
                c_share = (s / tot_cust_rev) * Decimal("100.0000")
                cust_hhi += c_share * c_share

        cust_conc = ConcentrationMetric(
            name="Customer Revenue Concentration",
            top_5_share_pct=top_5_cust_pct,
            top_10_share_pct=top_10_cust_pct,
            herfindahl_index=Decimal(str(round(float(cust_hhi), 2))),
            risk_assessment="HIGH_CONCENTRATION" if top_5_cust_pct > Decimal("0.5000") else ("MODERATE" if top_5_cust_pct > Decimal("0.3000") else "LOW"),
        )

        warning_msg = None
        if has_missing_costs:
            warning_msg = (
                "Migration 027 Notice: One or more products have unassigned unit costs. "
                "Product-level margins for affected SKUs are held as DATA_UNAVAILABLE to prevent cost distortion."
            )

        return UnitEconomicsReport(
            business_id=business_id,
            period_start=start_date,
            period_end=end_date,
            total_revenue=total_rev,
            variable_costs=variable_costs,
            fixed_costs=fixed_costs,
            contribution_margin=cm,
            contribution_margin_ratio=cm_ratio,
            break_even_revenue=be_revenue,
            margin_of_safety_revenue=mos_revenue,
            margin_of_safety_percent=mos_pct,
            product_economics=product_items,
            customer_concentration=cust_conc,
            product_concentration=prod_conc,
            data_sufficiency="PARTIAL" if has_missing_costs else "COMPLETE",
            missing_cost_warning=warning_msg,
        )
