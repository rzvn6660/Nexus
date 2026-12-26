"""POS & Operational Subledger Integration Bridge for NEXUS Finance Brain (Phase 4A).

Connects existing operational tables (`sales`, `sale_items`, `products`, `expenses`)
to the canonical General Ledger with strict idempotency, audit provenance,
refund handling, and zero-fabrication preservation of Migration 027 (nullable unit cost).
"""

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import select, and_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analytics.inventory.cost_semantics import CostStatus, classify_unit_cost
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.product import Product
from app.models.expense import Expense
from app.models.finance.account import Account
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    JournalSourceType,
)
from app.models.finance.opening_balances import OpeningBalanceBatch, OpeningBalanceStatus
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_integrity import verify_business_ledger_chain
from app.services.finance.ledger_service import LedgerService, LedgerError


class BridgeError(Exception):
    """Base exception for POS-to-Ledger bridge errors."""
    pass


class POSBridgeService:
    """
    Transforms operational retail sales and expenses into double-entry journal vouchers.
    """

    # Standard Account Code Mappings
    ACCOUNT_CASH = "1010"                  # Cash and Gateway Clearing
    ACCOUNT_SALES = "4010"                 # Gross Merchandise Sales
    ACCOUNT_DISCOUNT = "4110"              # Sales Discounts Allowed
    ACCOUNT_RETURNS = "4120"               # Sales Returns and Allowances
    ACCOUNT_TAX_PAYABLE = "2210"           # Sales Tax / VAT Output Payable
    ACCOUNT_COGS = "5010"                  # Cost of Goods Sold - Products
    ACCOUNT_INVENTORY = "1210"             # Merchandise Inventory Asset
    ACCOUNT_SUSPENSE_UNCOSTED = "1399"     # Suspense - Uncosted Inventory Holds

    EXPENSE_CATEGORY_MAP = {
        "Rent": "6010",
        "Utilities": "6020",
        "Payroll": "6030",
        "Marketing": "6040",
        "Logistics": "6050",
        "Supplies": "6060",
    }
    DEFAULT_EXPENSE_ACCOUNT = "6060"

    @classmethod
    def ensure_accounts_exist(cls, db: Session, business_id: str, currency: str = "AED") -> None:
        """Verify that mandatory accounts exist; seed defaults if Chart of Accounts is empty."""
        accounts = ChartOfAccountsService.list_accounts(db, business_id)
        if not accounts:
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=currency)

    @classmethod
    def sync_sale_to_ledger(
        cls,
        db: Session,
        business_id: str,
        sale_id: int,
        posted_by: Optional[str] = "pos_bridge",
    ) -> Dict[str, Any]:
        """
        Synchronize an individual Sale into a double-entry journal voucher.
        Guarantees complete idempotency: calling repeatedly will return the existing entry.
        Preserves Migration 027: if any product unit_cost is NULL, COGS is held in suspense.
        """
        cls.ensure_accounts_exist(db, business_id)

        # 1. Fetch sale with line items
        sale = db.execute(
            select(Sale).where(
                and_(
                    Sale.id == sale_id,
                    Sale.business_id == business_id,
                )
            )
        ).scalar_one_or_none()
        if not sale:
            raise BridgeError(f"Sale ID {sale_id} not found in business '{business_id}'.")

        source_ref = f"pos_sale_{sale.id}"

        # 2. Idempotency Gate: check if already posted
        existing = LedgerService.get_entry_by_source(
            db, business_id, JournalSourceType.POS_SALE.value, source_ref
        )
        if existing and existing.status == JournalEntryStatus.POSTED.value:
            return {
                "status": "ALREADY_POSTED",
                "sale_id": sale.id,
                "journal_entry_id": existing.id,
                "entry_number": existing.entry_number,
                "uncosted_hold": False,
            }

        # Handle refunds / cancellations
        is_refund = sale.status in ("refunded", "cancelled")

        # 3. Resolve accounts
        acc_cash = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_CASH)
        acc_sales = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_SALES)
        acc_discount = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_DISCOUNT)
        acc_returns = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_RETURNS)
        acc_tax = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_PAYABLE)

        if not acc_cash or not acc_sales:
            raise BridgeError("Required sales accounts (1010, 4010) are missing from Chart of Accounts.")

        # 4. Build Sales Revenue Lines
        lines = []
        sale_date = sale.transaction_date.date() if hasattr(sale.transaction_date, "date") else sale.transaction_date

        subtotal = Decimal(str(sale.subtotal)).quantize(Decimal("0.0001"))
        tax = Decimal(str(sale.tax_amount)).quantize(Decimal("0.0001"))
        discount = Decimal(str(sale.discount_amount)).quantize(Decimal("0.0001"))
        total = Decimal(str(sale.total_amount)).quantize(Decimal("0.0001"))

        if not is_refund:
            # Normal Sale
            # Dr Cash for total collected
            if total > 0:
                lines.append({
                    "account_id": acc_cash.id,
                    "debit_amount": total,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Cash / Gateway collection for invoice {sale.transaction_number}",
                })
            # Dr Discount for promotional allowance
            if discount > 0 and acc_discount:
                lines.append({
                    "account_id": acc_discount.id,
                    "debit_amount": discount,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Promotional discount allowed on {sale.transaction_number}",
                })
            # Cr Sales Revenue for gross subtotal
            if subtotal > 0:
                lines.append({
                    "account_id": acc_sales.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": subtotal,
                    "description": f"Merchandise sales revenue {sale.transaction_number}",
                })
            # Cr Tax Payable for VAT / Sales tax
            if tax > 0 and acc_tax:
                lines.append({
                    "account_id": acc_tax.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": tax,
                    "description": f"Sales tax / VAT output payable {sale.transaction_number}",
                })
        else:
            # Refunded / Cancelled Sale
            # Dr Sales Returns
            target_revenue_acc = acc_returns if acc_returns else acc_sales
            if subtotal > 0:
                lines.append({
                    "account_id": target_revenue_acc.id,
                    "debit_amount": subtotal,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Sales refund / return for invoice {sale.transaction_number}",
                })
            # Dr Tax Payable (relief of output tax obligation)
            if tax > 0 and acc_tax:
                lines.append({
                    "account_id": acc_tax.id,
                    "debit_amount": tax,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Tax adjustment on refund {sale.transaction_number}",
                })
            # Cr Cash (refund returned to buyer)
            if total > 0:
                lines.append({
                    "account_id": acc_cash.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": total,
                    "description": f"Customer refund payout for {sale.transaction_number}",
                })
            # Cr Discount (discount reversed)
            if discount > 0 and acc_discount:
                lines.append({
                    "account_id": acc_discount.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": discount,
                    "description": f"Discount reversed on refund {sale.transaction_number}",
                })

        # Exact balance verification
        total_debits = sum(line["debit_amount"] for line in lines)
        total_credits = sum(line["credit_amount"] for line in lines)
        if total_debits != total_credits:
            # Correct minor rounding delta on cash line if within 1 cent
            delta = total_debits - total_credits
            if abs(delta) <= Decimal("0.0100"):
                for line in lines:
                    if line["account_id"] == acc_cash.id:
                        if line["debit_amount"] > 0:
                            line["debit_amount"] -= delta
                        else:
                            line["credit_amount"] += delta
                        break

        # 5. Inventory & COGS Analysis (Preserving Migration 027)
        uncosted_items_count = 0
        total_cogs = Decimal("0.0000")
        sale_items = db.execute(
            select(SaleItem).where(SaleItem.sale_id == sale.id)
        ).scalars().all()

        for item in sale_items:
            product = db.execute(
                select(Product).where(Product.id == item.product_id)
            ).scalar_one_or_none()
            if not product:
                uncosted_items_count += 1
                continue
            cost_status = classify_unit_cost(
                product.unit_cost,
                getattr(product, "cost_applicability", None),
                product_name=product.name,
            )
            if cost_status == CostStatus.KNOWN_COST:
                cost = Decimal(str(product.unit_cost))
                qty = Decimal(str(item.quantity))
                total_cogs += cost * qty
            elif cost_status in (CostStatus.EXPLICIT_ZERO_COST, CostStatus.NOT_APPLICABLE):
                # Confirmed zero cost or non-applicable service: do not trigger uncosted hold or fabricate COGS
                continue
            else:
                uncosted_items_count += 1

        uncosted_hold = False
        if uncosted_items_count > 0:
            # Migration 027 preservation: DO NOT fabricate zero cost.
            # Sales entry is created, but COGS is held/quarantined.
            uncosted_hold = True
        elif total_cogs > Decimal("0.0000") and not is_refund:
            # All items are costed! Add COGS & Inventory lines
            acc_cogs = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_COGS)
            acc_inv = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_INVENTORY)
            if acc_cogs and acc_inv:
                lines.append({
                    "account_id": acc_cogs.id,
                    "debit_amount": total_cogs.quantize(Decimal("0.0001")),
                    "credit_amount": Decimal("0.0000"),
                    "description": f"COGS recognition for {sale.transaction_number}",
                })
                lines.append({
                    "account_id": acc_inv.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": total_cogs.quantize(Decimal("0.0001")),
                    "description": f"Inventory relief for {sale.transaction_number}",
                })

        # 6. Create & Post Journal Entry with Concurrency Idempotency Gate
        memo_text = f"POS sync: order #{sale.transaction_number}"
        if uncosted_hold:
            memo_text += f" | UNCOSTED_HOLD: {uncosted_items_count} items missing/unknown unit_cost"

        try:
            entry = LedgerService.create_journal_entry(
                db=db,
                business_id=business_id,
                entry_date=sale_date,
                accounting_date=sale_date,
                description=f"POS Sale: {sale.transaction_number} ({sale.status})",
                lines=lines,
                source_type=JournalSourceType.POS_SALE.value,
                source_id=source_ref,
                memo=memo_text,
                created_by=posted_by,
            )

            entry = LedgerService.post_entry(
                db=db,
                business_id=business_id,
                entry_id=entry.id,
                posted_by=posted_by,
                rationale=f"Automated POS sync for {sale.transaction_number}",
            )
            db.flush()
        except IntegrityError:
            # Concurrent worker or retry race condition detected by database uniqueness constraints
            db.rollback()
            existing = LedgerService.get_entry_by_source(
                db, business_id, JournalSourceType.POS_SALE.value, source_ref
            )
            if existing and existing.status in (JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value):
                return {
                    "status": "ALREADY_POSTED",
                    "sale_id": sale.id,
                    "journal_entry_id": existing.id,
                    "entry_number": existing.entry_number,
                    "uncosted_hold": False,
                }
            raise

        return {
            "status": "POSTED",
            "sale_id": sale.id,
            "journal_entry_id": entry.id,
            "entry_number": entry.entry_number,
            "uncosted_hold": uncosted_hold,
            "uncosted_items_count": uncosted_items_count,
            "total_cogs_recognized": str(total_cogs) if not uncosted_hold else "UNAVAILABLE",
        }

    @classmethod
    def sync_expense_to_ledger(
        cls,
        db: Session,
        business_id: str,
        expense_id: int,
        posted_by: Optional[str] = "expense_bridge",
    ) -> Dict[str, Any]:
        """
        Synchronize an operational Expense into a double-entry journal voucher.
        Idempotent: prevents duplicate expense postings.
        """
        cls.ensure_accounts_exist(db, business_id)

        expense = db.execute(
            select(Expense).where(
                and_(
                    Expense.id == expense_id,
                    Expense.business_id == business_id,
                )
            )
        ).scalar_one_or_none()
        if not expense:
            raise BridgeError(f"Expense ID {expense_id} not found in business '{business_id}'.")

        source_ref = f"expense_{expense.id}"

        # Idempotency Gate
        existing = LedgerService.get_entry_by_source(
            db, business_id, JournalSourceType.EXPENSE.value, source_ref
        )
        if existing and existing.status == JournalEntryStatus.POSTED.value:
            return {
                "status": "ALREADY_POSTED",
                "expense_id": expense.id,
                "journal_entry_id": existing.id,
                "entry_number": existing.entry_number,
            }

        # Resolve accounts
        acc_cash = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_CASH)
        exp_code = cls.EXPENSE_CATEGORY_MAP.get(expense.category, cls.DEFAULT_EXPENSE_ACCOUNT)
        acc_expense = ChartOfAccountsService.get_account_by_code(db, business_id, exp_code)

        if not acc_expense:
            acc_expense = ChartOfAccountsService.get_account_by_code(db, business_id, cls.DEFAULT_EXPENSE_ACCOUNT)
        if not acc_cash or not acc_expense:
            raise BridgeError("Required accounts for expense sync are missing from Chart of Accounts.")

        amount = Decimal(str(expense.amount)).quantize(Decimal("0.0001"))
        lines = [
            {
                "account_id": acc_expense.id,
                "debit_amount": amount,
                "credit_amount": Decimal("0.0000"),
                "description": f"{expense.category}: {expense.description}",
            },
            {
                "account_id": acc_cash.id,
                "debit_amount": Decimal("0.0000"),
                "credit_amount": amount,
                "description": f"Cash outflow for {expense.category}",
            },
        ]

        try:
            maker_id = getattr(expense, "created_by", None) or posted_by
            approver_id = getattr(expense, "approved_by", None) or posted_by
            is_auto_bridge = getattr(expense, "created_by", None) is None and posted_by in (
                "expense_bridge",
                "bulk_bridge_sync",
            )
            entry = LedgerService.create_journal_entry(
                db=db,
                business_id=business_id,
                entry_date=expense.expense_date,
                accounting_date=expense.expense_date,
                description=f"Expense: {expense.category} - {expense.description}",
                lines=lines,
                source_type=JournalSourceType.EXPENSE.value,
                source_id=source_ref,
                memo=f"Operational expense ID {expense.id} (Recurring: {expense.recurring})",
                created_by=maker_id,
            )

            entry = LedgerService.post_entry(
                db=db,
                business_id=business_id,
                entry_id=entry.id,
                posted_by=approver_id,
                rationale=f"Automated sync of operational expense {expense.id}",
                is_system_origin=is_auto_bridge,
            )
            db.flush()
        except IntegrityError:
            db.rollback()
            existing = LedgerService.get_entry_by_source(
                db, business_id, JournalSourceType.EXPENSE.value, source_ref
            )
            if existing and existing.status in (JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value):
                return {
                    "status": "ALREADY_POSTED",
                    "expense_id": expense.id,
                    "journal_entry_id": existing.id,
                    "entry_number": existing.entry_number,
                }
            raise

        return {
            "status": "POSTED",
            "expense_id": expense.id,
            "journal_entry_id": entry.id,
            "entry_number": entry.entry_number,
        }

    @classmethod
    def sync_all_operational_data(
        cls,
        db: Session,
        business_id: str,
        posted_by: Optional[str] = "bulk_bridge_sync",
    ) -> Dict[str, Any]:
        """
        Batch synchronize all unposted operational sales and expenses into the General Ledger.
        Returns detailed summary manifest and reconciliation statistics.
        """
        cls.ensure_accounts_exist(db, business_id)

        sales = db.execute(
            select(Sale.id).where(Sale.business_id == business_id).order_by(Sale.transaction_date)
        ).scalars().all()

        expenses = db.execute(
            select(Expense.id).where(Expense.business_id == business_id).order_by(Expense.expense_date)
        ).scalars().all()

        sales_posted = 0
        sales_skipped = 0
        uncosted_sales = 0
        for sid in sales:
            res = cls.sync_sale_to_ledger(db, business_id, sid, posted_by=posted_by)
            if res["status"] == "POSTED":
                sales_posted += 1
                if res.get("uncosted_hold"):
                    uncosted_sales += 1
            else:
                sales_skipped += 1

        expenses_posted = 0
        expenses_skipped = 0
        for eid in expenses:
            res = cls.sync_expense_to_ledger(db, business_id, eid, posted_by=posted_by)
            if res["status"] == "POSTED":
                expenses_posted += 1
            else:
                expenses_skipped += 1

        return {
            "business_id": business_id,
            "total_sales_evaluated": len(sales),
            "sales_posted": sales_posted,
            "sales_already_posted": sales_skipped,
            "uncosted_sales_holds": uncosted_sales,
            "total_expenses_evaluated": len(expenses),
            "expenses_posted": expenses_posted,
            "expenses_already_posted": expenses_skipped,
        }

    @classmethod
    def reconcile_operational_vs_ledger(cls, db: Session, business_id: str) -> Dict[str, Any]:
        """
        Reconcile total operational transactions against General Ledger journal postings.
        """
        op_sales_total = db.execute(
            select(func.coalesce(func.sum(Sale.total_amount), Decimal("0.00")))
            .where(and_(Sale.business_id == business_id, Sale.status == "completed"))
        ).scalar() or Decimal("0.00")

        op_expenses_total = db.execute(
            select(func.coalesce(func.sum(Expense.amount), Decimal("0.00")))
            .where(Expense.business_id == business_id)
        ).scalar() or Decimal("0.00")

        # Sum posted GL lines for sales
        acc_sales = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_SALES)
        gl_sales_subtotal = Decimal("0.00")
        if acc_sales:
            gl_sales_subtotal = db.execute(
                select(func.coalesce(func.sum(JournalLine.credit_amount), Decimal("0.0000")))
                .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
                .where(
                    and_(
                        JournalLine.business_id == business_id,
                        JournalLine.account_id == acc_sales.id,
                        JournalEntry.status == JournalEntryStatus.POSTED.value,
                    )
                )
            ).scalar() or Decimal("0.0000")

        coa_accounts_count = int(
            db.execute(select(func.count(Account.id)).where(Account.business_id == business_id)).scalar() or 0
        )
        posted_journal_entries_count = int(
            db.execute(
                select(func.count(JournalEntry.id)).where(
                    and_(
                        JournalEntry.business_id == business_id,
                        JournalEntry.status.in_(
                            [JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]
                        ),
                    )
                )
            ).scalar()
            or 0
        )
        chain_result = verify_business_ledger_chain(db, business_id)
        ledger_chain_status = str(chain_result.get("status", "EMPTY"))
        opening_balance_cutover_posted = bool(
            db.execute(
                select(OpeningBalanceBatch.id).where(
                    and_(
                        OpeningBalanceBatch.business_id == business_id,
                        OpeningBalanceBatch.status == OpeningBalanceStatus.POSTED.value,
                        OpeningBalanceBatch.journal_entry_id.is_not(None),
                    )
                )
            ).first()
        )
        sales_variance = (Decimal(str(op_sales_total)) - Decimal(str(gl_sales_subtotal))).quantize(
            Decimal("0.01")
        )

        if coa_accounts_count == 0 or posted_journal_entries_count == 0 or ledger_chain_status == "EMPTY":
            reconciliation_status = "UNINITIALIZED_PRE_028_GL"
            reconciliation_healthy = False
            requires_owner_cutover = True
            explanation = (
                f"Uninitialized General Ledger ({coa_accounts_count} accounts, "
                f"{posted_journal_entries_count} posted journals, chain={ledger_chain_status}). "
                f"Operational totals (sales={op_sales_total}, expenses={op_expenses_total}) "
                "have no verified GL ledger chain; owner-authorized COA and opening-balance cutover required."
            )
        elif ledger_chain_status != "VALID":
            reconciliation_status = "LEDGER_INTEGRITY_FAILED"
            reconciliation_healthy = False
            requires_owner_cutover = False
            explanation = f"Ledger chain integrity check failed (status={ledger_chain_status})."
        elif abs(sales_variance) <= Decimal("0.01"):
            reconciliation_status = "RECONCILED"
            reconciliation_healthy = True
            requires_owner_cutover = False
            explanation = "Operational completed sales reconcile with posted GL sales revenue and a valid ledger chain."
        elif opening_balance_cutover_posted and gl_sales_subtotal == Decimal("0.00"):
            reconciliation_status = "CUTOVER_OPENING_BALANCE_INITIALIZED"
            reconciliation_healthy = True
            requires_owner_cutover = False
            explanation = (
                "GL initialized via owner-approved Opening Balance cutover with a valid ledger chain; "
                "pre-cutover operational sales are bridged via Opening Balances rather than per-sale GL vouchers."
            )
        else:
            reconciliation_status = "VARIANCE_DETECTED"
            reconciliation_healthy = False
            requires_owner_cutover = False
            explanation = (
                f"Operational completed sales ({op_sales_total}) differ from posted GL sales credits "
                f"({gl_sales_subtotal}) by {sales_variance}."
            )

        return {
            "operational_completed_sales_total": str(op_sales_total),
            "operational_expenses_total": str(op_expenses_total),
            "gl_sales_credit_total": str(gl_sales_subtotal),
            "sales_variance": str(sales_variance),
            "coa_accounts_count": coa_accounts_count,
            "posted_journal_entries_count": posted_journal_entries_count,
            "ledger_chain_status": ledger_chain_status,
            "opening_balance_cutover_posted": opening_balance_cutover_posted,
            "requires_owner_cutover": requires_owner_cutover,
            "reconciliation_status": reconciliation_status,
            "reconciliation_healthy": reconciliation_healthy,
            "explanation": explanation,
        }
