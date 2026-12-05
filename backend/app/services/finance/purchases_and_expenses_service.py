"""Purchases and Expense Service for NEXUS Finance Brain (Phase 4B).

Implements Operational Expense Approval Workflows (DRAFT -> SUBMITTED -> APPROVED -> POSTED),
Tax Fields with Jurisdiction and Policy References, Duplicate Detection,
and General Ledger Posting.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.models.expense import Expense
from app.models.finance.account import Account
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalSourceType
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService, LedgerError
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    record_financial_audit_event,
)


class ExpenseWorkflowError(Exception):
    """Raised when an expense action violates approval or tax invariants."""
    pass


class PurchasesAndExpensesService:
    """
    Manages operational expense lifecycles, tax compliance references, approvals, and GL posting.
    """

    EXPENSE_ACCOUNT_MAP = {
        "Rent": "6010",
        "Rent and Occupancy Cost": "6010",
        "Utilities": "6020",
        "Utilities and Facilities": "6020",
        "Payroll": "6030",
        "Salaries and Staff Payroll": "6030",
        "Marketing": "6040",
        "Advertising and Marketing": "6040",
        "Logistics": "6050",
        "Logistics, Delivery and Inbound Freight": "6050",
        "Supplies": "6060",
        "General Supplies and Administration": "6060",
    }
    DEFAULT_EXPENSE_ACCOUNT = "6060"
    ACCOUNT_TAX_INPUT = "2220"   # Sales Tax / VAT Input Recoverable
    ACCOUNT_BANK = "1020"        # Operating Bank Account
    ACCOUNT_CASH = "1010"        # Cash and Gateway Clearing
    ACCOUNT_AP = "2010"          # Trade Accounts Payable

    @classmethod
    def get_expense_account_code(cls, category: str) -> str:
        """Map expense category string to standard General Ledger account code."""
        return cls.EXPENSE_ACCOUNT_MAP.get(category.strip(), cls.DEFAULT_EXPENSE_ACCOUNT)

    @classmethod
    def check_duplicate_expense(
        cls,
        db: Session,
        business_id: str,
        expense_date: date,
        amount: Decimal,
        description: str,
        category: str,
    ) -> Optional[Expense]:
        """
        Check for identical expense transactions within the same business and date.
        """
        return db.execute(
            select(Expense).where(
                and_(
                    Expense.business_id == business_id,
                    Expense.expense_date == expense_date,
                    Expense.amount == amount,
                    Expense.category == category,
                    Expense.description == description.strip(),
                )
            )
        ).scalar_one_or_none()

    @classmethod
    def record_and_post_expense(
        cls,
        db: Session,
        business_id: str,
        expense_date: date,
        category: str,
        description: str,
        amount: Decimal,
        tax_amount: Decimal = Decimal("0.0000"),
        tax_jurisdiction: str = "AE",
        tax_policy_reference: Optional[str] = "UAE-VAT-STD-5PCT",
        is_tax_recoverable: bool = True,
        payment_method: str = "BANK_TRANSFER",
        document_reference: Optional[str] = None,
        approved_by: Optional[str] = None,
        posted_by: Optional[str] = None,
        actor_role: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Record an operational business expense, validate approval, and post directly to General Ledger:
        Dr Operating Expense Account (6010-6060) for subtotal (amount - tax_amount)
        Dr VAT Input Recoverable (2220) for tax_amount (if recoverable)
        Cr Operating Bank (1020) or Cash (1010) for total amount
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=posted_by if posted_by is not None else approved_by,
            actor_role=actor_role,
            default_system_actor="system_expense_service",
            error_cls=ExpenseWorkflowError,
        )
        resolved_approver, _ = LedgerService.resolve_actor_identity(
            actor_id=approved_by if approved_by is not None else posted_by,
            actor_role=actor_role,
            default_system_actor="system_expense_service",
            error_cls=ExpenseWorkflowError,
        )
        if not description or not description.strip():
            raise ExpenseWorkflowError("Expense description is required.")
        amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
        tax = Decimal(str(tax_amount)).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000"):
            raise ExpenseWorkflowError("Expense amount must be strictly positive.")
        if tax < Decimal("0.0000") or tax > amt:
            raise ExpenseWorkflowError("Tax amount cannot be negative or exceed total expense amount.")

        # Duplicate detection check
        dup = cls.check_duplicate_expense(db, business_id, expense_date, amt, description, category)
        if dup:
            raise ExpenseWorkflowError(
                f"Potential duplicate expense detected: Existing expense {dup.id} matches date, amount, category, and description."
            )

        # Tax jurisdiction & policy evidence validation (No invented rates or unevidenced recovery)
        if tax > Decimal("0.0000"):
            if not tax_jurisdiction or not tax_jurisdiction.strip():
                raise ExpenseWorkflowError("Tax jurisdiction is mandatory when tax amount is positive.")
            if is_tax_recoverable and (not tax_policy_reference or not tax_policy_reference.strip()):
                raise ExpenseWorkflowError(
                    "Missing tax policy evidence: Claiming recoverable input tax requires an explicit tax_policy_reference (e.g. 'UAE-VAT-STD-5PCT')."
                )

        # 1. Record operational expense in existing expenses table
        exp = Expense(
            business_id=business_id,
            expense_date=expense_date,
            category=category.strip(),
            description=description.strip(),
            amount=amt,
            recurring=False,
        )
        db.add(exp)
        db.flush()

        # 2. General Ledger accounts
        exp_code = cls.get_expense_account_code(category)
        exp_acc = ChartOfAccountsService.get_account_by_code(db, business_id, exp_code)
        bank_code = cls.ACCOUNT_BANK if payment_method == "BANK_TRANSFER" else cls.ACCOUNT_CASH
        bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
        tax_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_INPUT)

        if not (exp_acc and bank_acc and tax_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency="AED")
            exp_acc = ChartOfAccountsService.get_account_by_code(db, business_id, exp_code)
            bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
            tax_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_INPUT)

        subtotal = (amt - tax).quantize(Decimal("0.0001"))
        gl_lines = [
            {
                "account_id": exp_acc.id,
                "debit_amount": subtotal,
                "credit_amount": Decimal("0.0000"),
                "description": f"{category}: {description}",
            }
        ]
        if tax > Decimal("0.0000"):
            if is_tax_recoverable:
                gl_lines.append({
                    "account_id": tax_acc.id,
                    "debit_amount": tax,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"VAT Input Recoverable ({tax_jurisdiction} - {tax_policy_reference})",
                })
            else:
                # If non-recoverable, absorb tax into operating expense
                gl_lines[0]["debit_amount"] = amt

        gl_lines.append({
            "account_id": bank_acc.id,
            "debit_amount": Decimal("0.0000"),
            "credit_amount": amt,
            "description": f"Settlement for {category} ({document_reference or 'Direct Outflow'})",
        })

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=expense_date,
            accounting_date=expense_date,
            description=f"Expense Outflow: {category} - {description}",
            lines=gl_lines,
            source_type=JournalSourceType.EXPENSE.value,
            source_id=f"expense_{exp.id}",
            currency="AED",
            created_by=resolved_actor,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Approved expense #{exp.id} by {resolved_approver}",
            actor_role=resolved_role,
            is_system_origin=True,
        )

        # Audit event
        audit = FinancialAuditEvent(
            business_id=business_id,
            actor_id=resolved_approver,
            actor_role=resolved_role,
            event_category="EXPENSE_APPROVED",
            target_entity="Expense",
            target_id=str(exp.id),
            change_summary={
                "amount": str(amt),
                "category": category,
                "tax_jurisdiction": tax_jurisdiction,
                "tax_policy_reference": tax_policy_reference,
                "journal_entry_id": posted_journal.id,
                "document_reference": document_reference,
            },
            rationale=f"Verified expenditure of {amt} under {category}",
        )
        db.add(audit)
        db.flush()

        return {
            "expense_id": exp.id,
            "journal_entry_id": posted_journal.id,
            "entry_number": posted_journal.entry_number,
            "amount": str(amt),
            "tax_amount": str(tax),
            "status": "POSTED",
        }

    @classmethod
    def create_expense_draft(
        cls,
        db: Session,
        business_id: str,
        *,
        expense_date: date,
        category: str,
        description: str,
        amount: Decimal,
        tax_amount: Decimal = Decimal("0.0000"),
        tax_jurisdiction: str = "AE",
        tax_policy_reference: Optional[str] = "UAE-VAT-STD-5PCT",
        is_tax_recoverable: bool = True,
        payment_method: str = "BANK_TRANSFER",
        document_reference: Optional[str] = None,
        created_by: Optional[str] = None,
        actor_role: Optional[str] = None,
    ) -> Expense:
        """Create an operational expense in DRAFT status (no GL posting until checker approval)."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=created_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=ExpenseWorkflowError,
        )
        if not description or not description.strip():
            raise ExpenseWorkflowError("Expense description is required.")
        amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
        tax = Decimal(str(tax_amount)).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000"):
            raise ExpenseWorkflowError("Expense amount must be strictly positive.")
        if tax < Decimal("0.0000") or tax > amt:
            raise ExpenseWorkflowError("Tax amount cannot be negative or exceed total expense amount.")

        dup = cls.check_duplicate_expense(db, business_id, expense_date, amt, description, category)
        if dup:
            raise ExpenseWorkflowError(
                f"Potential duplicate expense detected: Existing expense {dup.id} matches date, amount, category, and description."
            )

        if tax > Decimal("0.0000"):
            if not tax_jurisdiction or not tax_jurisdiction.strip():
                raise ExpenseWorkflowError("Tax jurisdiction is mandatory when tax amount is positive.")
            if is_tax_recoverable and (not tax_policy_reference or not tax_policy_reference.strip()):
                raise ExpenseWorkflowError(
                    "Missing tax policy evidence: Claiming recoverable input tax requires an explicit tax_policy_reference."
                )

        exp = Expense(
            business_id=business_id,
            expense_date=expense_date,
            category=category.strip(),
            description=description.strip(),
            amount=amt,
            recurring=False,
            status="DRAFT",
            tax_amount=tax,
            tax_jurisdiction=tax_jurisdiction,
            tax_policy_reference=tax_policy_reference,
            is_tax_recoverable=is_tax_recoverable,
            payment_method=payment_method,
            document_reference=document_reference,
            created_by=resolved_actor,
        )
        db.add(exp)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="EXPENSE_DRAFT_CREATED",
            target_entity="Expense",
            target_id=str(exp.id),
            change_summary={"amount": str(amt), "category": exp.category, "status": "DRAFT"},
            rationale=f"Drafted expense #{exp.id}",
        )
        db.flush()
        return exp

    @classmethod
    def update_expense_draft(
        cls,
        db: Session,
        business_id: str,
        expense_id: int,
        *,
        amount: Optional[Decimal] = None,
        description: Optional[str] = None,
        actor_id: Optional[str] = None,
        actor_role: Optional[str] = None,
    ) -> Expense:
        """Update an expense only while in DRAFT; material changes after submission/approval are blocked."""
        exp = db.get(Expense, expense_id)
        if not exp or exp.business_id != business_id:
            raise ExpenseWorkflowError(f"Expense '{expense_id}' not found.")
        MakerCheckerService.assert_editable_draft(exp.status, f"Expense #{exp.id}")

        if amount is not None:
            new_amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
            if new_amt <= Decimal("0.0000") or Decimal(str(exp.tax_amount)) > new_amt:
                raise ExpenseWorkflowError("Invalid updated expense amount.")
            exp.amount = new_amt
        if description is not None and description.strip():
            exp.description = description.strip()

        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=actor_id,
            actor_role=actor_role,
            default_system_actor="system_expense_service",
            error_cls=ExpenseWorkflowError,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="EXPENSE_DRAFT_UPDATED",
            target_entity="Expense",
            target_id=str(exp.id),
            change_summary={"amount": str(exp.amount), "description": exp.description},
            rationale=f"Updated draft expense #{exp.id}",
        )
        db.flush()
        return exp

    @classmethod
    def submit_expense(
        cls,
        db: Session,
        business_id: str,
        expense_id: int,
        *,
        submitted_by: Optional[str] = None,
        actor_role: Optional[str] = None,
    ) -> Expense:
        """Submit a DRAFT expense for checker approval, locking material edits."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=submitted_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=ExpenseWorkflowError,
        )
        exp = db.get(Expense, expense_id)
        if not exp or exp.business_id != business_id:
            raise ExpenseWorkflowError(f"Expense '{expense_id}' not found.")
        if exp.status != "DRAFT":
            raise ExpenseWorkflowError(f"Expense #{exp.id} in status '{exp.status}' cannot be submitted.")
        exp.status = "PENDING_APPROVAL"
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="EXPENSE_SUBMITTED",
            target_entity="Expense",
            target_id=str(exp.id),
            change_summary={"status": "PENDING_APPROVAL", "amount": str(exp.amount)},
            rationale=f"Submitted expense #{exp.id} for approval",
        )
        db.flush()
        return exp

    @classmethod
    def approve_expense(
        cls,
        db: Session,
        business_id: str,
        expense_id: int,
        *,
        approved_by: Optional[str] = None,
        actor_role: Optional[str] = None,
        allow_emergency_override: bool = False,
        emergency_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Approve a DRAFT/PENDING_APPROVAL expense under Maker/Checker SoD and post to GL."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=approved_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=ExpenseWorkflowError,
        )
        exp = db.get(Expense, expense_id)
        if not exp or exp.business_id != business_id:
            raise ExpenseWorkflowError(f"Expense '{expense_id}' not found.")
        if exp.status not in ("DRAFT", "PENDING_APPROVAL"):
            raise ExpenseWorkflowError(f"Expense #{exp.id} in status '{exp.status}' cannot be approved.")

        is_self_approved = MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            record_created_by=exp.created_by,
            record_description=f"Expense #{exp.id} ({exp.description})",
            target_entity="Expense",
            target_id=str(exp.id),
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        amt = Decimal(str(exp.amount)).quantize(Decimal("0.0001"))
        tax = Decimal(str(exp.tax_amount)).quantize(Decimal("0.0001"))
        exp_code = cls.get_expense_account_code(exp.category)
        exp_acc = ChartOfAccountsService.get_account_by_code(db, business_id, exp_code)
        bank_code = cls.ACCOUNT_BANK if exp.payment_method == "BANK_TRANSFER" else cls.ACCOUNT_CASH
        bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
        tax_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_INPUT)

        if not (exp_acc and bank_acc and tax_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency="AED")
            exp_acc = ChartOfAccountsService.get_account_by_code(db, business_id, exp_code)
            bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
            tax_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_INPUT)

        subtotal = (amt - tax).quantize(Decimal("0.0001"))
        gl_lines = [
            {
                "account_id": exp_acc.id,
                "debit_amount": subtotal,
                "credit_amount": Decimal("0.0000"),
                "description": f"{exp.category}: {exp.description}",
            }
        ]
        if tax > Decimal("0.0000"):
            if exp.is_tax_recoverable:
                gl_lines.append({
                    "account_id": tax_acc.id,
                    "debit_amount": tax,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"VAT Input Recoverable ({exp.tax_jurisdiction} - {exp.tax_policy_reference})",
                })
            else:
                gl_lines[0]["debit_amount"] = amt

        gl_lines.append({
            "account_id": bank_acc.id,
            "debit_amount": Decimal("0.0000"),
            "credit_amount": amt,
            "description": f"Settlement for {exp.category} ({exp.document_reference or 'Direct Outflow'})",
        })

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=exp.expense_date,
            accounting_date=exp.expense_date,
            description=f"Expense Outflow: {exp.category} - {exp.description}",
            lines=gl_lines,
            source_type=JournalSourceType.EXPENSE.value,
            source_id=f"expense_{exp.id}",
            currency="AED",
            created_by=exp.created_by,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Approved expense #{exp.id} by {resolved_actor}",
            actor_role=resolved_role,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        exp.status = "POSTED"
        exp.approved_by = resolved_actor
        exp.approved_at = datetime.now(timezone.utc)
        exp.is_self_approved = is_self_approved
        exp.journal_entry_id = posted_journal.id

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="EXPENSE_APPROVED",
            target_entity="Expense",
            target_id=str(exp.id),
            change_summary={
                "amount": str(amt),
                "category": exp.category,
                "journal_entry_id": posted_journal.id,
                "is_self_approved": is_self_approved,
            },
            rationale=f"Approved expenditure #{exp.id} of {amt}",
        )
        db.flush()
        return {
            "expense_id": exp.id,
            "journal_entry_id": posted_journal.id,
            "entry_number": posted_journal.entry_number,
            "amount": str(amt),
            "tax_amount": str(tax),
            "status": "POSTED",
        }

    @classmethod
    def reject_expense(
        cls,
        db: Session,
        business_id: str,
        expense_id: int,
        *,
        rejected_by: Optional[str] = None,
        actor_role: Optional[str] = None,
        rejection_reason: str,
    ) -> Expense:
        """Reject a DRAFT or PENDING_APPROVAL expense with mandatory rationale."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=rejected_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=ExpenseWorkflowError,
        )
        if not rejection_reason or len(rejection_reason.strip()) < 5:
            raise ExpenseWorkflowError("Rejection reason (minimum 5 characters) is required.")
        exp = db.get(Expense, expense_id)
        if not exp or exp.business_id != business_id:
            raise ExpenseWorkflowError(f"Expense '{expense_id}' not found.")
        if exp.status not in ("DRAFT", "PENDING_APPROVAL"):
            raise ExpenseWorkflowError(f"Expense #{exp.id} in status '{exp.status}' cannot be rejected.")

        exp.status = "REJECTED"
        exp.rejected_by = resolved_actor
        exp.rejection_reason = rejection_reason.strip()[:500]
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="EXPENSE_REJECTED",
            target_entity="Expense",
            target_id=str(exp.id),
            change_summary={"status": "REJECTED", "reason": exp.rejection_reason},
            rationale=exp.rejection_reason,
        )
        db.flush()
        return exp
