"""WP-50C: Explicit 4-state inventory unit cost semantics.

Preserves Migration 027 zero-fabrication guarantees:
- KNOWN_COST: `unit_cost` is non-null and strictly > 0.
- EXPLICIT_ZERO_COST: `unit_cost` is non-null and == 0 (confirmed zero, e.g. free bonus unit).
- UNKNOWN_COST: `unit_cost` is NULL (missing/unprovided — NEVER converted to zero).
- NOT_APPLICABLE: item explicitly marked `cost_applicability == 'NOT_APPLICABLE'`
  (e.g. non-stock service or virtual item).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from typing import Any

from sqlalchemy import and_, func, or_

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
ZERO = Decimal("0.0000")
UNCALOGED_PRODUCT_PREFIX = "Uncataloged Product"


class CostStatus(str, Enum):
    KNOWN_COST = "KNOWN_COST"
    EXPLICIT_ZERO_COST = "EXPLICIT_ZERO_COST"
    UNKNOWN_COST = "UNKNOWN_COST"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class CostApplicability(str, Enum):
    APPLICABLE = "APPLICABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


def is_uncataloged_product_name(product_name: str | None) -> bool:
    """Detect legacy auto-created placeholder products whose historical 0.00 cost is ambiguous."""
    return bool(product_name) and product_name.strip().startswith(UNCALOGED_PRODUCT_PREFIX)


def classify_unit_cost(
    unit_cost: Decimal | float | str | None,
    cost_applicability: str | None = None,
    *,
    product_name: str | None = None,
) -> CostStatus:
    """Classify a unit cost into one of four explicit, non-fabricated states.

    Historical policy (WP-50R):
    - Legacy DataGateway auto-created `Uncataloged Product ...` rows stored `0.00`
      before WP-50R switched creation to `NULL`. Without rewriting historical rows,
      any `Uncataloged Product*` row with `unit_cost == 0` is classified as
      `UNKNOWN_COST` rather than `EXPLICIT_ZERO_COST`.
    - Genuine named catalog products with `unit_cost == 0.00` stay `EXPLICIT_ZERO_COST`.
    """
    if (cost_applicability or "").strip().upper() == CostApplicability.NOT_APPLICABLE.value:
        return CostStatus.NOT_APPLICABLE
    if unit_cost is None:
        return CostStatus.UNKNOWN_COST
    dec = Decimal(str(unit_cost))
    if dec == Decimal(0):
        if is_uncataloged_product_name(product_name):
            return CostStatus.UNKNOWN_COST
        return CostStatus.EXPLICIT_ZERO_COST
    return CostStatus.KNOWN_COST


def compute_line_valuation(
    quantity: Decimal | float | str,
    unit_cost: Decimal | float | str | None,
    cost_applicability: str | None = None,
    *,
    product_name: str | None = None,
    quantize_to: Decimal = Q4,
) -> tuple[CostStatus, Decimal | None, Decimal | None]:
    """Return `(cost_status, normalized_unit_cost, line_value)` without null-to-zero coercion."""
    status = classify_unit_cost(
        unit_cost,
        cost_applicability,
        product_name=product_name,
    )
    qty = Decimal(str(quantity))
    if status in (CostStatus.NOT_APPLICABLE, CostStatus.UNKNOWN_COST):
        return status, None, None
    cost = Decimal(str(unit_cost)).quantize(quantize_to, rounding=ROUND_HALF_UP)
    val = (qty * cost).quantize(quantize_to, rounding=ROUND_HALF_UP)
    return status, cost, val


def format_csv_cost(value: Decimal | None) -> str:
    """Format nullable cost/value for CSV export: blank string for NULL, explicit 0.0000 for zero."""
    if value is None:
        return ""
    return str(Decimal(str(value)).quantize(Q4, rounding=ROUND_HALF_UP))


def unknown_cost_sql_expr(
    unit_cost_col: Any,
    product_name_col: Any,
    cost_applicability_col: Any | None = None,
) -> Any:
    """SQL boolean predicate identifying UNKNOWN_COST rows consistently across all queries.

    Matches:
    - `unit_cost IS NULL`, OR
    - legacy auto-created `Uncataloged Product*` rows with ambiguous `unit_cost == 0`.
    Excludes rows explicitly marked `cost_applicability == 'NOT_APPLICABLE'`.
    Preserves genuine named `EXPLICIT_ZERO_COST` (`0.00`) rows as costed.
    """
    ambig_zero = and_(
        unit_cost_col == 0,
        product_name_col.like(f"{UNCALOGED_PRODUCT_PREFIX}%"),
    )
    is_unknown = or_(unit_cost_col.is_(None), ambig_zero)
    if cost_applicability_col is not None:
        return and_(
            func.coalesce(cost_applicability_col, CostApplicability.APPLICABLE.value)
            != CostApplicability.NOT_APPLICABLE.value,
            is_unknown,
        )
    return is_unknown
