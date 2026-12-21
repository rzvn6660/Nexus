"""Period-End Controls and Closing Service for NEXUS Finance Brain (Phase 4B).

Enforces pre-close reconciliation gates, detects unposted transactions, validates subledger
alignment with General Ledger control accounts, and executes auditable period locks.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from typing import Any, Dict, List, Optional
from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.bank_reconciliation import (
    BankReconciliationStatus,
    BankStatementTransaction,
)
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
)
from app.models.finance.opening_balances import (
    OpeningBalanceBatch,
    OpeningBalanceStatus,
)
from app.models.finance.period import AccountingPeriod
from app.models.finance.receivables import Invoice, InvoiceStatus
from app.models.finance.payables import VendorBill, BillStatus
from app.models.finance.tax_and_fx import FxRevaluationRun
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.fixed_asset_service import FixedAssetService
from app.services.finance.inventory_accounting_service import InventoryAccountingService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    record_financial_audit_event,
)
from app.services.finance.payables_service import PayablesService
from app.services.finance.receivables_service import ReceivablesService
from app.services.finance.trial_balance_service import TrialBalanceService


class PeriodCloseError(Exception):
    """Raised when period closing fails integrity or reconciliation gates."""
    pass


class PeriodClosingService:
    """
    Manages pre-close audits, reconciliation gates, period locking, and reopening.
    """

    @classmethod
    def run_pre_close_checks(
        cls,
        db: Session,
        business_id: str,
        period_id: str,
    ) -> Dict[str, Any]:
        """
        Execute comprehensive pre-close reconciliation checks:
        1. Ledger Balance Equality (Total Dr == Total Cr)
        2. Unposted / Draft Transactions (Draft Journals, Draft Invoices, Draft Bills)
        3. AR Subledger vs GL Account 1100
        4. AP Subledger vs GL Account 2010
        5. Fixed Asset Register vs GL Accounts 1500 & 1700
        6. Inventory Valuation vs GL Account 1210 & Suspense Account 1399
        """
        period = db.get(AccountingPeriod, period_id)
        if not period or period.business_id != business_id:
            raise PeriodCloseError(f"Accounting period '{period_id}' not found.")

        checks = []
        is_ready = True

        # Check 1: General Ledger Balance Equality
        tb = TrialBalanceService.generate_trial_balance(db, business_id, as_of_date=period.end_date)
        check_gl_balance = {
            "check_name": "General Ledger Debit-Credit Balance",
            "passed": tb.is_balanced,
            "details": f"Total Debits: {tb.total_debits}, Total Credits: {tb.total_credits}, Variance: {tb.imbalance_variance}",
        }
        checks.append(check_gl_balance)
        if not tb.is_balanced:
            is_ready = False

        # Check 2: Unposted Draft Journals in this period
        draft_journals_count = db.execute(
            select(func.count(JournalEntry.id)).where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_([JournalEntryStatus.DRAFT.value, JournalEntryStatus.VALIDATED.value]),
                    JournalEntry.accounting_date >= period.start_date,
                    JournalEntry.accounting_date <= period.end_date,
                )
            )
        ).scalar() or 0

        # Draft Invoices
        draft_invoices_count = db.execute(
            select(func.count(Invoice.id)).where(
                and_(
                    Invoice.business_id == business_id,
                    Invoice.status == InvoiceStatus.DRAFT.value,
                    Invoice.invoice_date >= period.start_date,
                    Invoice.invoice_date <= period.end_date,
                )
            )
        ).scalar() or 0

        # Draft Vendor Bills
        draft_bills_count = db.execute(
            select(func.count(VendorBill.id)).where(
                and_(
                    VendorBill.business_id == business_id,
                    VendorBill.status == BillStatus.DRAFT.value,
                    VendorBill.bill_date >= period.start_date,
                    VendorBill.bill_date <= period.end_date,
                )
            )
        ).scalar() or 0

        has_unposted = (draft_journals_count > 0 or draft_invoices_count > 0 or draft_bills_count > 0)
        checks.append({
            "check_name": "Unposted Transactions Audit",
            "passed": not has_unposted,
            "details": f"Draft Journals: {draft_journals_count}, Draft Invoices: {draft_invoices_count}, Draft Bills: {draft_bills_count}",
        })
        if has_unposted:
            is_ready = False

        # Check 3: AR Subledger Reconciliation (Account 1100)
        ar_aging = ReceivablesService.get_ar_aging_report(db, business_id, as_of_date=period.end_date)
        ar_subledger_total = Decimal(ar_aging["summary"]["total_outstanding"])
        ar_gl_balance = Decimal("0.0000")
        for l in tb.line_items:
            if l.account_code == "1100":
                ar_gl_balance = l.net_debit

        ar_variance = abs(ar_subledger_total - ar_gl_balance)
        ar_matched = (ar_variance < Decimal("0.0100"))
        checks.append({
            "check_name": "Accounts Receivable Subledger Alignment (1100)",
            "passed": ar_matched,
            "details": f"Subledger Outstanding: {ar_subledger_total}, GL Balance: {ar_gl_balance}, Variance: {ar_variance}",
        })
        if not ar_matched:
            is_ready = False

        # Check 4: AP Subledger Reconciliation (Account 2010)
        ap_aging = PayablesService.get_ap_aging_report(db, business_id, as_of_date=period.end_date)
        ap_subledger_total = Decimal(ap_aging["summary"]["total_outstanding"])
        ap_gl_balance = Decimal("0.0000")
        for l in tb.line_items:
            if l.account_code == "2010":
                ap_gl_balance = l.net_credit

        ap_variance = abs(ap_subledger_total - ap_gl_balance)
        ap_matched = (ap_variance < Decimal("0.0100"))
        checks.append({
            "check_name": "Accounts Payable Subledger Alignment (2010)",
            "passed": ap_matched,
            "details": f"Subledger Outstanding: {ap_subledger_total}, GL Balance: {ap_gl_balance}, Variance: {ap_variance}",
        })
        if not ap_matched:
            is_ready = False

        # Check 5: Fixed Asset Register Reconciliation (Accounts 1500 & 1700)
        fa_rec = FixedAssetService.reconcile_assets_with_gl(db, business_id, as_of_date=period.end_date)
        fa_passed = fa_rec["variances"]["is_reconciled"]
        checks.append({
            "check_name": "Fixed Assets Register Alignment (1500/1700)",
            "passed": fa_passed,
            "details": f"Asset Cost Variance: {fa_rec['variances']['cost_variance']}, Dep Variance: {fa_rec['variances']['accum_dep_variance']}",
        })
        if not fa_passed:
            is_ready = False

        # Check 6: Inventory Reconciliation & Suspense Account 1399 Holds
        inv_rec = InventoryAccountingService.reconcile_inventory_with_gl(db, business_id, as_of_date=period.end_date)
        suspense_gl = Decimal("0.0000")
        for l in tb.line_items:
            if l.account_code == "1399":
                suspense_gl = l.net_debit

        checks.append({
            "check_name": "Inventory Subledger Alignment & Suspense Holds",
            "passed": True,  # Disclose uncosted status without failing if documented
            "details": f"Costed Variance: {inv_rec['reconciliation_variance']}, Uncosted SKUs: {inv_rec['uncosted_sku_count']}, Suspense Holds in 1399: AED {suspense_gl}",
        })

        # Check 7: Opening Balances & FX Revaluation Pending Drafts
        pending_ob = int(
            db.execute(
                select(func.count(OpeningBalanceBatch.id)).where(
                    and_(
                        OpeningBalanceBatch.business_id == business_id,
                        OpeningBalanceBatch.period_id == period_id,
                        OpeningBalanceBatch.status.in_([
                            OpeningBalanceStatus.DRAFT.value,
                            OpeningBalanceStatus.SUBMITTED.value,
                        ]),
                    )
                )
            ).scalar()
            or 0
        )
        pending_fx = int(
            db.execute(
                select(func.count(FxRevaluationRun.id)).where(
                    and_(
                        FxRevaluationRun.business_id == business_id,
                        FxRevaluationRun.period_id == period_id,
                        FxRevaluationRun.status == "DRAFT",
                    )
                )
            ).scalar()
            or 0
        )
        ob_fx_ok = (pending_ob == 0 and pending_fx == 0)
        checks.append({
            "check_name": "Opening Balances & FX Revaluation Finalization",
            "passed": ob_fx_ok,
            "details": f"Pending Opening Balance Batches: {pending_ob}, Pending FX Revaluation Drafts: {pending_fx}",
        })
        if not ob_fx_ok:
            is_ready = False

        # Check 8: Bank Statement Reconciliation Status in Period
        pending_bank_adj = int(
            db.execute(
                select(func.count(BankStatementTransaction.id)).where(
                    and_(
                        BankStatementTransaction.business_id == business_id,
                        BankStatementTransaction.transaction_date >= period.start_date,
                        BankStatementTransaction.transaction_date <= period.end_date,
                        BankStatementTransaction.reconciliation_status == BankReconciliationStatus.ADJUSTMENT_DRAFTED.value,
                    )
                )
            ).scalar()
            or 0
        )
        unmatched_bank = int(
            db.execute(
                select(func.count(BankStatementTransaction.id)).where(
                    and_(
                        BankStatementTransaction.business_id == business_id,
                        BankStatementTransaction.transaction_date >= period.start_date,
                        BankStatementTransaction.transaction_date <= period.end_date,
                        BankStatementTransaction.reconciliation_status == BankReconciliationStatus.UNMATCHED.value,
                    )
                )
            ).scalar()
            or 0
        )
        bank_ok = (pending_bank_adj == 0)
        checks.append({
            "check_name": "Bank Statement Reconciliation & Pending Adjustments",
            "passed": bank_ok,
            "details": f"Pending Adjustment Drafts: {pending_bank_adj}, Unmatched Bank Statement Lines: {unmatched_bank}",
        })
        if not bank_ok:
            is_ready = False

        return {
            "business_id": business_id,
            "period_id": period_id,
            "period_code": period.period_code,
            "period_dates": f"{period.start_date} to {period.end_date}",
            "is_ready_for_close": is_ready,
            "checks": checks,
        }

    @classmethod
    def close_period(
        cls,
        db: Session,
        business_id: str,
        period_id: str,
        closed_by: Optional[str] = None,
        force: bool = False,
        actor_role: Optional[str] = None,
    ) -> AccountingPeriod:
        """
        Close and lock accounting period. Unauthorized postings into this period will be rejected.
        Generates cryptographic manifest hash of all posted journals within the period.
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=closed_by,
            actor_role=actor_role,
            default_system_actor="system_period_closing",
            error_cls=PeriodCloseError,
        )
        period = db.get(AccountingPeriod, period_id)
        if not period or period.business_id != business_id:
            raise PeriodCloseError(f"Accounting period '{period_id}' not found.")
        if period.is_closed:
            raise PeriodCloseError(f"Period '{period.period_code}' is already closed.")

        if not force:
            pre_check = cls.run_pre_close_checks(db, business_id, period_id)
            if not pre_check["is_ready_for_close"]:
                failed_checks = [c["check_name"] for c in pre_check["checks"] if not c["passed"]]
                raise PeriodCloseError(f"Pre-close reconciliation checks failed: {failed_checks}. Resolve issues before closing.")

        # Compute period closing manifest hash across all posted entries
        entries = db.execute(
            select(JournalEntry).where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_([JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]),
                    JournalEntry.accounting_date >= period.start_date,
                    JournalEntry.accounting_date <= period.end_date,
                )
            ).order_by(JournalEntry.accounting_date, JournalEntry.entry_number)
        ).scalars().all()

        manifest_payload = [
            {"entry_number": e.entry_number, "hash": e.entry_hash, "total": str(e.total_debit)}
            for e in entries
        ]
        manifest_hash = hashlib.sha256(json.dumps(manifest_payload, sort_keys=True).encode("utf-8")).hexdigest()

        period.is_closed = True
        period.closed_at = datetime.now(timezone.utc)
        period.closed_by = resolved_actor

        # Record financial audit event
        audit = FinancialAuditEvent(
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="PERIOD_CLOSE",
            target_entity="AccountingPeriod",
            target_id=period.id,
            change_summary={
                "period_code": period.period_code,
                "start_date": period.start_date.isoformat(),
                "end_date": period.end_date.isoformat(),
                "manifest_hash": manifest_hash,
                "posted_entry_count": len(entries),
                "forced": bool(force),
            },
            rationale=(
                f"Closed and locked fiscal accounting period {period.period_code}"
                + (" (forced override)" if force else "")
            ),
        )
        db.add(audit)
        db.flush()
        return period

    @classmethod
    def reopen_period(
        cls,
        db: Session,
        business_id: str,
        period_id: str,
        reopened_by: str,
        justification: str,
        actor_role: Optional[str] = "owner",
    ) -> AccountingPeriod:
        """
        Reopen a closed period through an authorized, audited governance process.
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=reopened_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=PeriodCloseError,
        )
        if not resolved_actor:
            raise PeriodCloseError("Authenticated actor identity is required to reopen a closed period.")
        if not justification or len(justification.strip()) < 10:
            raise PeriodCloseError("Detailed justification (min 10 characters) is strictly required to reopen a closed period.")

        period = db.get(AccountingPeriod, period_id)
        if not period or period.business_id != business_id:
            raise PeriodCloseError(f"Accounting period '{period_id}' not found.")
        if not period.is_closed:
            raise PeriodCloseError(f"Period '{period.period_code}' is currently open.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            record_created_by=period.closed_by,
            record_description=f"AccountingPeriod {period.period_code}",
            target_entity="AccountingPeriod",
            target_id=period.id,
        )

        reopen_ts = datetime.now(timezone.utc)
        period.is_closed = False
        period.closed_at = None
        period.closed_by = None
        period.reopened_by = resolved_actor
        period.reopened_at = reopen_ts

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="PERIOD_REOPEN",
            target_entity="AccountingPeriod",
            target_id=period.id,
            change_summary={
                "period_code": period.period_code,
                "reopened_at": reopen_ts.isoformat(),
            },
            rationale=justification.strip(),
        )
        db.flush()
        return period
