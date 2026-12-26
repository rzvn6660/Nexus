"""Inventory Accounting Service for NEXUS Finance Brain (Phase 4B).

Manages stock receipts, dispatches, physical stocktake adjustments with reason codes,
and General Ledger reconciliation. Strictly enforces the Migration 027 Nullable Cost
Invariant: missing unit costs remain unavailable and are never silently converted to zero.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from app.analytics.inventory.cost_semantics import CostStatus, classify_unit_cost
from app.models.inventory import Inventory
from app.models.product import Product
from app.models.finance.account import Account
from app.models.finance.inventory_movement import (
    InventoryMovement,
    MovementReasonCode,
    MovementStatus,
    MovementType,
)
from app.models.finance.journal import JournalSourceType
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService, LedgerError


class InventoryAccountingError(Exception):
    """Base exception for inventory accounting operations."""
    pass


class InventoryAccountingService:
    """
    Core service for inventory subledger control and general ledger alignment.
    """

    ACCOUNT_INVENTORY = "1210"        # Merchandise Inventory Asset
    ACCOUNT_COGS = "5010"             # Cost of Goods Sold - Finished Merchandise
    ACCOUNT_SUSPENSE_UNCOSTED = "1399"# Suspense - Uncosted Inventory Holds
    ACCOUNT_AP = "2010"               # Trade Accounts Payable
    ACCOUNT_BANK = "1020"             # Operating Bank Account

    @classmethod
    def record_receipt(
        cls,
        db: Session,
        business_id: str,
        product_id: int,
        quantity: int,
        unit_cost: Optional[Decimal] = None,
        reference: Optional[str] = None,
        movement_date: Optional[date] = None,
        payment_method: str = "CREDIT",
        posted_by: Optional[str] = None,
        actor_role: Optional[str] = None,
    ) -> InventoryMovement:
        """
        Record inbound stock receipt and update operational stock.
        If unit_cost is known, posts: Dr Inventory Asset (1210), Cr AP (2010) or Bank (1020).
        If unit_cost is None (Migration 027), marks UNCOSTED_HOLD without fabricating zero cost.
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=posted_by,
            actor_role=actor_role,
            default_system_actor="system_inventory_service",
            error_cls=InventoryAccountingError,
        )
        if quantity <= 0:
            raise InventoryAccountingError("Receipt quantity must be strictly positive.")
        mov_date = movement_date or date.today()

        product = db.get(Product, product_id)
        if not product or (product.business_id and product.business_id != business_id):
            raise InventoryAccountingError(f"Product {product_id} not found in business {business_id}.")

        inv = db.execute(
            select(Inventory).where(
                and_(
                    Inventory.business_id == business_id,
                    Inventory.product_id == product_id,
                )
            )
        ).scalar_one_or_none()
        if not inv:
            inv = Inventory(business_id=business_id, product_id=product_id, stock_quantity=0, reorder_threshold=10)
            db.add(inv)
            db.flush()

        stock_before = inv.stock_quantity
        stock_after = stock_before + quantity
        inv.stock_quantity = stock_after

        # Determine effective unit cost using 4-state semantics (WP-50T)
        raw_effective_cost = unit_cost if unit_cost is not None else product.unit_cost
        cost_status = classify_unit_cost(
            raw_effective_cost,
            getattr(product, "cost_applicability", None),
            product_name=product.name,
        )
        effective_cost = (
            raw_effective_cost
            if cost_status in (CostStatus.KNOWN_COST, CostStatus.EXPLICIT_ZERO_COST)
            else None
        )

        movement = InventoryMovement(
            business_id=business_id,
            product_id=product_id,
            movement_date=mov_date,
            movement_type=MovementType.RECEIPT.value,
            quantity=quantity,
            unit_cost=effective_cost,
            reason_code=MovementReasonCode.PURCHASE_RECEIPT.value,
            stock_before=stock_before,
            stock_after=stock_after,
            status=MovementStatus.POSTED.value,
            reference=reference,
            approved_by=resolved_actor,
            approved_at=datetime.now(timezone.utc),
        )
        movement.calculate_valuation()
        if cost_status == CostStatus.EXPLICIT_ZERO_COST:
            movement.valuation_status = CostStatus.EXPLICIT_ZERO_COST.value
        elif cost_status == CostStatus.NOT_APPLICABLE:
            movement.valuation_status = CostStatus.NOT_APPLICABLE.value
        db.add(movement)
        db.flush()

        # If valuation is known (strictly KNOWN_COST), post inventory capitalization to General Ledger
        if (
            cost_status == CostStatus.KNOWN_COST
            and movement.valuation_status == "VALUED"
            and movement.total_cost is not None
            and movement.total_cost > Decimal("0.0000")
        ):
            inv_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_INVENTORY)
            credit_code = cls.ACCOUNT_BANK if payment_method == "BANK" else cls.ACCOUNT_AP
            credit_acc = ChartOfAccountsService.get_account_by_code(db, business_id, credit_code)

            if not (inv_acc and credit_acc):
                ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency="AED")
                inv_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_INVENTORY)
                credit_acc = ChartOfAccountsService.get_account_by_code(db, business_id, credit_code)

            gl_lines = [
                {
                    "account_id": inv_acc.id,
                    "debit_amount": movement.total_cost,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Stock Receipt: {quantity}x {product.sku}",
                },
                {
                    "account_id": credit_acc.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": movement.total_cost,
                    "description": f"Settlement Obligation for {quantity}x {product.sku}",
                },
            ]

            journal = LedgerService.create_journal_entry(
                db=db,
                business_id=business_id,
                entry_date=mov_date,
                accounting_date=mov_date,
                description=f"Inventory Receipt: {product.sku} ({quantity} units)",
                lines=gl_lines,
                source_type=JournalSourceType.MANUAL.value,
                source_id=f"inv_receipt_{movement.id}",
                currency="AED",
                created_by=resolved_actor,
            )
            posted_journal = LedgerService.post_entry(
                db=db,
                business_id=business_id,
                entry_id=journal.id,
                posted_by=resolved_actor,
                rationale=f"Capitalized stock receipt for {product.sku}",
                actor_role=resolved_role,
                is_system_origin=True,
            )
            movement.journal_entry_id = posted_journal.id

        db.flush()
        return movement

    @classmethod
    def create_stock_adjustment(
        cls,
        db: Session,
        business_id: str,
        product_id: int,
        counted_quantity: int,
        reason_code: str,
        movement_date: Optional[date] = None,
        reference: Optional[str] = None,
    ) -> InventoryMovement:
        """
        Create a draft stock adjustment for approval subsequent to a physical stocktake.
        """
        if counted_quantity < 0:
            raise InventoryAccountingError("Physical stock count cannot be negative.")
        mov_date = movement_date or date.today()

        product = db.get(Product, product_id)
        if not product or (product.business_id and product.business_id != business_id):
            raise InventoryAccountingError(f"Product {product_id} not found.")

        inv = db.execute(
            select(Inventory).where(
                and_(
                    Inventory.business_id == business_id,
                    Inventory.product_id == product_id,
                )
            )
        ).scalar_one_or_none()
        current_stock = inv.stock_quantity if inv else 0
        diff = counted_quantity - current_stock

        if diff == 0:
            raise InventoryAccountingError("Stock count matches system balance; zero adjustment required.")

        delta_qty = abs(diff)
        default_reason = MovementReasonCode.STOCKTAKE_GAIN.value if diff > 0 else MovementReasonCode.STOCKTAKE_LOSS.value
        effective_reason = reason_code or default_reason

        adj_cost_status = classify_unit_cost(
            product.unit_cost,
            getattr(product, "cost_applicability", None),
            product_name=product.name,
        )
        adj_unit_cost = (
            product.unit_cost
            if adj_cost_status in (CostStatus.KNOWN_COST, CostStatus.EXPLICIT_ZERO_COST)
            else None
        )

        movement = InventoryMovement(
            business_id=business_id,
            product_id=product_id,
            movement_date=mov_date,
            movement_type=MovementType.ADJUSTMENT.value,
            quantity=delta_qty,
            unit_cost=adj_unit_cost,
            reason_code=effective_reason,
            stock_before=current_stock,
            stock_after=counted_quantity,
            status=MovementStatus.DRAFT.value,
            reference=reference,
        )
        movement.calculate_valuation()
        if adj_cost_status == CostStatus.EXPLICIT_ZERO_COST:
            movement.valuation_status = CostStatus.EXPLICIT_ZERO_COST.value
        elif adj_cost_status == CostStatus.NOT_APPLICABLE:
            movement.valuation_status = CostStatus.NOT_APPLICABLE.value
        db.add(movement)
        db.flush()
        return movement

    @classmethod
    def approve_and_post_adjustment(
        cls,
        db: Session,
        business_id: str,
        movement_id: str,
        approved_by: Optional[str] = None,
        actor_role: Optional[str] = None,
    ) -> InventoryMovement:
        """
        Approve draft stock adjustment, adjust operational stock, and post to General Ledger:
        If Gain: Dr Inventory Asset (1210), Cr Cost of Goods Sold (5010)
        If Loss: Dr Cost of Goods Sold / Shrinkage (5010), Cr Inventory Asset (1210)
        CRITICAL: If product unit_cost is None, blocks false financial assertion and flags missing cost.
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=approved_by,
            actor_role=actor_role,
            default_system_actor="system_inventory_service",
            error_cls=InventoryAccountingError,
        )
        movement = db.get(InventoryMovement, movement_id)
        if not movement or movement.business_id != business_id:
            raise InventoryAccountingError(f"Movement '{movement_id}' not found.")
        if movement.status != MovementStatus.DRAFT.value:
            raise InventoryAccountingError(f"Movement is in status '{movement.status}', cannot be approved.")

        # Update operational inventory table
        inv = db.execute(
            select(Inventory).where(
                and_(
                    Inventory.business_id == business_id,
                    Inventory.product_id == movement.product_id,
                )
            )
        ).scalar_one_or_none()
        if not inv:
            inv = Inventory(business_id=business_id, product_id=movement.product_id, stock_quantity=movement.stock_after)
            db.add(inv)
        else:
            inv.stock_quantity = movement.stock_after

        movement.status = MovementStatus.POSTED.value
        movement.approved_by = resolved_actor
        movement.approved_at = datetime.now(timezone.utc)

        # Financial posting (strictly KNOWN_COST only; WP-50T)
        diff = movement.stock_after - movement.stock_before
        mov_product = movement.product
        mov_cost_status = classify_unit_cost(
            movement.unit_cost,
            getattr(mov_product, "cost_applicability", None) if mov_product else None,
            product_name=getattr(mov_product, "name", None) if mov_product else None,
        )
        if (
            mov_cost_status == CostStatus.KNOWN_COST
            and movement.valuation_status == "VALUED"
            and movement.unit_cost is not None
            and movement.total_cost is not None
            and movement.total_cost > Decimal("0.0000")
        ):
            inv_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_INVENTORY)
            cogs_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_COGS)

            if not (inv_acc and cogs_acc):
                ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency="AED")
                inv_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_INVENTORY)
                cogs_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_COGS)

            if diff > 0:
                # Gain: Dr Inventory, Cr COGS/Shrinkage recovery
                gl_lines = [
                    {"account_id": inv_acc.id, "debit_amount": movement.total_cost, "credit_amount": Decimal("0.0000"), "description": f"Stock Gain: {movement.product.sku}"},
                    {"account_id": cogs_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": movement.total_cost, "description": f"Stocktake Gain Recovery: {movement.product.sku}"},
                ]
            else:
                # Loss: Dr COGS/Shrinkage, Cr Inventory
                gl_lines = [
                    {"account_id": cogs_acc.id, "debit_amount": movement.total_cost, "credit_amount": Decimal("0.0000"), "description": f"Stock Shrinkage/Loss: {movement.product.sku}"},
                    {"account_id": inv_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": movement.total_cost, "description": f"Inventory Write-down: {movement.product.sku}"},
                ]

            journal = LedgerService.create_journal_entry(
                db=db,
                business_id=business_id,
                entry_date=movement.movement_date,
                accounting_date=movement.movement_date,
                description=f"Stocktake Adjustment: {movement.product.sku} ({Decimal(str(diff)):+.4f} units)",
                lines=gl_lines,
                source_type=JournalSourceType.MANUAL.value,
                source_id=f"inv_adjustment_{movement.id}",
                currency="AED",
                created_by=resolved_actor,
            )
            posted_journal = LedgerService.post_entry(
                db=db,
                business_id=business_id,
                entry_id=journal.id,
                posted_by=resolved_actor,
                rationale=f"Approved physical inventory variance for {movement.product.sku}",
                actor_role=resolved_role,
                is_system_origin=True,
            )
            movement.journal_entry_id = posted_journal.id

        db.flush()
        return movement

    @classmethod
    def reconcile_inventory_with_gl(
        cls,
        db: Session,
        business_id: str,
        as_of_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Reconcile operational stock records with General Ledger Account 1210.
        Preserves Migration 027: Discloses uncosted SKUs without fabricating values.
        """
        ref_date = as_of_date or date.today()

        # Query operational inventory joined with product
        items = db.execute(
            select(Inventory, Product)
            .join(Product, Inventory.product_id == Product.id)
            .where(Inventory.business_id == business_id)
        ).all()

        total_costed_valuation = Decimal("0.0000")
        costed_sku_count = 0
        uncosted_sku_count = 0
        uncosted_units = 0

        breakdown = []
        for inv, prod in items:
            cost_status = classify_unit_cost(
                prod.unit_cost,
                getattr(prod, "cost_applicability", None),
                product_name=prod.name,
            )
            if cost_status == CostStatus.KNOWN_COST:
                val = (Decimal(str(inv.stock_quantity)) * prod.unit_cost).quantize(Decimal("0.0001"))
                total_costed_valuation += val
                costed_sku_count += 1
                breakdown.append({
                    "product_id": prod.id,
                    "sku": prod.sku,
                    "name": prod.name,
                    "stock_quantity": inv.stock_quantity,
                    "unit_cost": str(prod.unit_cost),
                    "total_valuation": str(val),
                    "status": "VALUED",
                    "cost_status": cost_status.value,
                })
            elif cost_status == CostStatus.EXPLICIT_ZERO_COST:
                costed_sku_count += 1
                breakdown.append({
                    "product_id": prod.id,
                    "sku": prod.sku,
                    "name": prod.name,
                    "stock_quantity": inv.stock_quantity,
                    "unit_cost": str(Decimal("0.0000")),
                    "total_valuation": str(Decimal("0.0000")),
                    "status": CostStatus.EXPLICIT_ZERO_COST.value,
                    "cost_status": cost_status.value,
                })
            elif cost_status == CostStatus.NOT_APPLICABLE:
                breakdown.append({
                    "product_id": prod.id,
                    "sku": prod.sku,
                    "name": prod.name,
                    "stock_quantity": inv.stock_quantity,
                    "unit_cost": None,
                    "total_valuation": None,
                    "status": CostStatus.NOT_APPLICABLE.value,
                    "cost_status": cost_status.value,
                })
            else:
                uncosted_sku_count += 1
                uncosted_units += inv.stock_quantity
                breakdown.append({
                    "product_id": prod.id,
                    "sku": prod.sku,
                    "name": prod.name,
                    "stock_quantity": inv.stock_quantity,
                    "unit_cost": None,
                    "total_valuation": None,
                    "status": "UNAVAILABLE_MISSING_COST",
                    "cost_status": cost_status.value,
                })

        # Query General Ledger Account 1210 and Account 1399 balances
        inv_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_INVENTORY)
        gl_balance = Decimal("0.0000")
        suspense_balance = Decimal("0.0000")
        if inv_acc:
            from app.services.finance.trial_balance_service import TrialBalanceService
            tb = TrialBalanceService.generate_trial_balance(db, business_id, as_of_date=ref_date)
            for l in tb.line_items:
                if l.account_code == cls.ACCOUNT_INVENTORY:
                    gl_balance = l.net_debit
                elif l.account_code == "1399":
                    suspense_balance = l.net_debit

        variance = (total_costed_valuation - gl_balance).quantize(Decimal("0.0001"))
        valuation_status = "COMPLETE" if uncosted_sku_count == 0 else "PARTIALLY_UNAVAILABLE_MISSING_COSTS"

        return {
            "business_id": business_id,
            "as_of_date": ref_date.isoformat(),
            "currency": "AED",
            "valuation_status": valuation_status,
            "operational_valuation_costed": str(total_costed_valuation),
            "gl_account_1210_balance": str(gl_balance),
            "gl_account_1399_suspense_balance": str(suspense_balance),
            "reconciliation_variance": str(variance),
            "costed_sku_count": costed_sku_count,
            "uncosted_sku_count": uncosted_sku_count,
            "uncosted_units": uncosted_units,
            "items": breakdown,
        }
