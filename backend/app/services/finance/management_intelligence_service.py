"""WP-18 Management Intelligence & Business Performance Service.

Provides GL-grounded executive overview, profitability, financial position,
working capital, cash management, explainable local forecasting, KPI catalogue,
and reporting data-quality checks. Zero external LLM calls, zero fabricated figures.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.finance.account import Account, AccountSubtype
from app.models.finance.advances_prepayments import (
    AdvancePrepaymentStatus,
    CustomerAdvance,
    VendorPrepayment,
)
from app.models.finance.bank_reconciliation import (
    BankReconciliationStatus,
    BankStatementTransaction,
)
from app.models.finance.commercial import CustomerQuotation, PurchaseOrder, SalesOrder
from app.models.finance.intelligence import FinancialBudget
from app.models.finance.journal import JournalEntry, JournalEntryStatus, JournalLine
from app.models.finance.payables import BillStatus, Supplier, VendorBill
from app.models.finance.receivables import CreditNote, CreditNoteStatus, Invoice, InvoiceStatus
from app.models.tenant import Business
from app.services.finance.financial_statement_service import FinancialStatementService
from app.services.finance.fpa_budgeting_service import FPABudgetingService


def _d(val: Any) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.0001"))


def _safe_pct(numerator: Decimal, denominator: Decimal) -> str | None:
    if denominator == Decimal("0.0000"):
        return None
    return str(((numerator / denominator) * Decimal(100)).quantize(Decimal("0.01")))


def _safe_ratio(numerator: Decimal, denominator: Decimal) -> str | None:
    if denominator == Decimal("0.0000"):
        return None
    return str((numerator / denominator).quantize(Decimal("0.01")))


def _gl_control_balance(db: Session, business_id: str, account_code: str, as_of_date: date) -> Decimal | None:
    acc = db.execute(
        select(Account).where(Account.business_id == business_id, Account.account_code == account_code)
    ).scalar_one_or_none()
    if not acc:
        return None
    row = db.execute(
        select(
            func.coalesce(func.sum(JournalLine.debit_amount), 0),
            func.coalesce(func.sum(JournalLine.credit_amount), 0),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalEntry.business_id == business_id,
            JournalEntry.status == JournalEntryStatus.POSTED.value,
            JournalEntry.accounting_date <= as_of_date,
            JournalLine.account_id == acc.id,
        )
    ).one()
    dr = _d(row[0])
    cr = _d(row[1])
    return (dr - cr) if acc.normal_balance == "DEBIT" else (cr - dr)


class ManagementIntelligenceService:
    """Grounded management reporting, KPI catalogue, and data-quality diagnostics."""

    @classmethod
    def list_budgets(cls, db: Session, business_id: str) -> list[dict[str, Any]]:
        budgets = db.execute(
            select(FinancialBudget)
            .where(FinancialBudget.business_id == business_id)
            .order_by(FinancialBudget.fiscal_year.desc(), FinancialBudget.version.desc(), FinancialBudget.created_at.desc())
        ).scalars().all()
        rows: list[dict[str, Any]] = []
        for b in budgets:
            rev_total = sum(
                (Decimal(str(ln.budgeted_amount or 0)) for ln in (b.lines or []) if str(ln.account_category or "").upper() == "REVENUE"),
                Decimal("0.00"),
            )
            exp_total = sum(
                (Decimal(str(ln.budgeted_amount or 0)) for ln in (b.lines or []) if str(ln.account_category or "").upper() != "REVENUE"),
                Decimal("0.00"),
            )
            rows.append({
                "id": b.id,
                "business_id": b.business_id,
                "name": b.name,
                "budget_name": b.name,
                "fiscal_year": b.fiscal_year,
                "version": b.version,
                "version_number": b.version,
                "status": b.status,
                "currency": b.currency,
                "total_revenue_budget": str(rev_total),
                "total_expense_budget": str(exp_total),
                "approved_by": b.approved_by,
                "created_at": b.created_at.isoformat() if b.created_at else None,
            })
        return rows

    @classmethod
    def evaluate_data_quality(
        cls, db: Session, business_id: str, *, as_of_date: date | None = None
    ) -> dict[str, Any]:
        ref_date = as_of_date or datetime.now(UTC).date()
        checks: list[dict[str, Any]] = []

        # 1. Core COA control account mappings
        required_codes = {
            "1020": "Operating Bank Account",
            "1100": "Trade Accounts Receivable",
            "2010": "Trade Accounts Payable",
            "4010": "Gross Merchandise Sales",
            "2150": "Customer Advances / Deposits",
            "1310": "Vendor Prepayments / Advances",
        }
        present_codes = set(
            db.execute(
                select(Account.account_code).where(
                    Account.business_id == business_id,
                    Account.account_code.in_(list(required_codes.keys())),
                )
            )
            .scalars()
            .all()
        )
        missing_codes = [c for c in required_codes if c not in present_codes]
        checks.append({
            "check_id": "COA_CONTROL_MAPPINGS",
            "status": "PASS" if not missing_codes else "WARN",
            "message": (
                "All core control accounts mapped."
                if not missing_codes
                else f"Missing control accounts: {', '.join(missing_codes)}"
            ),
            "details": {"missing_codes": missing_codes},
        })

        # 2. Unbalanced posted journals
        unbalanced_rows = db.execute(
            select(
                JournalEntry.id,
                JournalEntry.entry_number,
                func.coalesce(func.sum(JournalLine.debit_amount), 0).label("dr"),
                func.coalesce(func.sum(JournalLine.credit_amount), 0).label("cr"),
            )
            .join(JournalLine, JournalLine.journal_entry_id == JournalEntry.id)
            .where(
                JournalEntry.business_id == business_id,
                JournalEntry.status == JournalEntryStatus.POSTED.value,
            )
            .group_by(JournalEntry.id, JournalEntry.entry_number)
            .having(func.sum(JournalLine.debit_amount) != func.sum(JournalLine.credit_amount))
        ).all()
        checks.append({
            "check_id": "BALANCED_POSTED_JOURNALS",
            "status": "PASS" if not unbalanced_rows else "FAIL",
            "message": (
                "All posted journals balance (debits == credits)."
                if not unbalanced_rows
                else f"{len(unbalanced_rows)} unbalanced posted journal(s) detected."
            ),
            "details": {"unbalanced_entries": [r[1] for r in unbalanced_rows]},
        })

        # 3. Unposted DRAFT documents excluded from GL statements
        draft_invoices = db.execute(
            select(func.count(Invoice.id)).where(
                Invoice.business_id == business_id, Invoice.status == InvoiceStatus.DRAFT.value
            )
        ).scalar_one()
        draft_bills = db.execute(
            select(func.count(VendorBill.id)).where(
                VendorBill.business_id == business_id, VendorBill.status == BillStatus.DRAFT.value
            )
        ).scalar_one()
        draft_cns = db.execute(
            select(func.count(CreditNote.id)).where(
                CreditNote.business_id == business_id, CreditNote.status == CreditNoteStatus.DRAFT.value
            )
        ).scalar_one()
        checks.append({
            "check_id": "DRAFT_DOCUMENTS_EXCLUDED",
            "status": "INFO",
            "message": f"Excluded from GL & statements: {draft_invoices} draft invoice(s), {draft_bills} draft bill(s), {draft_cns} draft credit note(s).",
            "details": {
                "draft_invoices": int(draft_invoices),
                "draft_bills": int(draft_bills),
                "draft_credit_notes": int(draft_cns),
            },
        })

        # 4. Subledger vs GL control account reconciliation (AR 1100, AP 2010, Advances 2150, Prepayments 1310)
        ar_subledger = _d(
            db.execute(
                select(func.coalesce(func.sum(Invoice.balance_due), 0)).where(
                    Invoice.business_id == business_id,
                    Invoice.invoice_date <= ref_date,
                    Invoice.status.in_([
                        InvoiceStatus.ISSUED.value,
                        InvoiceStatus.OVERDUE.value,
                        InvoiceStatus.PARTIALLY_PAID.value,
                    ]),
                )
            ).scalar_one()
        )
        ap_subledger = _d(
            db.execute(
                select(func.coalesce(func.sum(VendorBill.balance_due), 0)).where(
                    VendorBill.business_id == business_id,
                    VendorBill.bill_date <= ref_date,
                    VendorBill.status.in_([BillStatus.APPROVED.value, BillStatus.PARTIALLY_PAID.value]),
                )
            ).scalar_one()
        )
        adv_subledger = _d(
            db.execute(
                select(
                    func.coalesce(
                        func.sum(
                            CustomerAdvance.amount
                            - CustomerAdvance.applied_amount
                            - CustomerAdvance.refunded_amount
                        ),
                        0,
                    )
                ).where(
                    CustomerAdvance.business_id == business_id,
                    CustomerAdvance.receipt_date <= ref_date,
                    CustomerAdvance.status.in_([
                        AdvancePrepaymentStatus.POSTED.value,
                        AdvancePrepaymentStatus.PARTIALLY_APPLIED.value,
                    ]),
                )
            ).scalar_one()
        )
        vpp_subledger = _d(
            db.execute(
                select(
                    func.coalesce(
                        func.sum(
                            VendorPrepayment.amount
                            - VendorPrepayment.applied_amount
                            - VendorPrepayment.refunded_amount
                        ),
                        0,
                    )
                ).where(
                    VendorPrepayment.business_id == business_id,
                    VendorPrepayment.payment_date <= ref_date,
                    VendorPrepayment.status.in_([
                        AdvancePrepaymentStatus.POSTED.value,
                        AdvancePrepaymentStatus.PARTIALLY_APPLIED.value,
                    ]),
                )
            ).scalar_one()
        )

        ar_gl = _gl_control_balance(db, business_id, "1100", ref_date)
        ap_gl = _gl_control_balance(db, business_id, "2010", ref_date)
        adv_gl = _gl_control_balance(db, business_id, "2150", ref_date)
        vpp_gl = _gl_control_balance(db, business_id, "1310", ref_date)

        discrepancies: list[dict[str, str]] = []
        for label, sub_val, gl_val in [
            ("AR (1100)", ar_subledger, ar_gl),
            ("AP (2010)", ap_subledger, ap_gl),
            ("Customer Advances (2150)", adv_subledger, adv_gl),
            ("Vendor Prepayments (1310)", vpp_subledger, vpp_gl),
        ]:
            if gl_val is not None and abs(sub_val - gl_val) > Decimal("0.0100"):
                discrepancies.append({
                    "control": label,
                    "subledger": str(sub_val),
                    "gl": str(gl_val),
                    "difference": str((sub_val - gl_val).quantize(Decimal("0.0001"))),
                })

        checks.append({
            "check_id": "SUBLEDGER_GL_RECONCILIATION",
            "status": "PASS" if not discrepancies else "FAIL",
            "message": (
                "AR, AP, Customer Advances, and Vendor Prepayments subledgers reconcile with GL."
                if not discrepancies
                else f"{len(discrepancies)} subledger-to-GL discrepancy(ies) detected."
            ),
            "details": {"discrepancies": discrepancies},
        })

        # 5. Unreconciled bank lines
        unrecon_cnt = db.execute(
            select(func.count(BankStatementTransaction.id)).where(
                BankStatementTransaction.business_id == business_id,
                BankStatementTransaction.reconciliation_status == BankReconciliationStatus.UNMATCHED.value,
            )
        ).scalar_one()
        checks.append({
            "check_id": "BANK_UNRECONCILED_LINES",
            "status": "PASS" if unrecon_cnt == 0 else "WARN",
            "message": (
                "No unmatched bank statement lines."
                if unrecon_cnt == 0
                else f"{unrecon_cnt} unmatched bank statement line(s) require reconciliation."
            ),
            "details": {"unmatched_count": int(unrecon_cnt)},
        })

        overall = "FAIL" if any(c["status"] == "FAIL" for c in checks) else (
            "WARN" if any(c["status"] == "WARN" for c in checks) else "PASS"
        )
        return {
            "business_id": business_id,
            "as_of_date": ref_date.isoformat(),
            "overall_status": overall,
            "checks": checks,
        }

    @classmethod
    def get_management_summary(
        cls,
        db: Session,
        business_id: str,
        *,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        biz = db.get(Business, business_id)
        currency = biz.currency if biz else "AED"

        pnl = FinancialStatementService.generate_income_statement(
            db, business_id, start_date=start_date, end_date=end_date
        )
        pnl_primary = pnl.get("primary", {}) if isinstance(pnl, dict) else {}
        bs = FinancialStatementService.generate_balance_sheet(
            db, business_id, as_of_date=end_date
        )
        cf = FinancialStatementService.generate_cash_flow_statement(
            db, business_id, start_date=start_date, end_date=end_date
        )

        revenue = (_d(pnl_primary.get("net_revenue", 0)) + _d(pnl_primary.get("other_income", 0))).quantize(Decimal("0.0001"))
        cogs = _d(pnl_primary.get("cogs", 0))
        gross_profit = (_d(pnl_primary.get("gross_profit", 0)) + _d(pnl_primary.get("other_income", 0))).quantize(Decimal("0.0001"))
        opex = _d(pnl_primary.get("total_operating_expenses", 0))
        operating_profit = (_d(pnl_primary.get("operating_income_ebit", 0)) + _d(pnl_primary.get("other_income", 0))).quantize(Decimal("0.0001"))
        net_profit = _d(pnl_primary.get("net_income", 0))

        assets_blk = bs.get("assets", {})
        liab_blk = bs.get("liabilities", {})
        eq_blk = bs.get("equity", {})
        current_assets = _d(assets_blk.get("total_current_assets", 0))
        total_assets = _d(assets_blk.get("total_assets", 0))
        current_liabilities = _d(liab_blk.get("total_current_liabilities", 0))
        total_liabilities = _d(liab_blk.get("total_liabilities", 0))
        equity = _d(eq_blk.get("total_equity", 0))
        working_capital = (current_assets - current_liabilities).quantize(Decimal("0.0001"))

        # Cash & Bank from CASH_AND_EQUIVALENTS accounts
        cash_codes = db.execute(
            select(Account.account_code).where(
                Account.business_id == business_id,
                Account.account_subtype == AccountSubtype.CASH_AND_EQUIVALENTS.value,
            )
        ).scalars().all()
        cash_balance = sum(
            ((_gl_control_balance(db, business_id, c, end_date) or Decimal("0.0000")) for c in cash_codes),
            Decimal("0.0000"),
        ).quantize(Decimal("0.0001"))

        ar_balance = _gl_control_balance(db, business_id, "1100", end_date) or Decimal("0.0000")
        ap_balance = _gl_control_balance(db, business_id, "2010", end_date) or Decimal("0.0000")
        cust_adv_balance = _gl_control_balance(db, business_id, "2150", end_date) or Decimal("0.0000")
        vendor_pp_balance = _gl_control_balance(db, business_id, "1310", end_date) or Decimal("0.0000")

        period_days = max(1, (end_date - start_date).days + 1)
        dso_days = (
            str(((ar_balance / revenue) * Decimal(period_days)).quantize(Decimal("0.1")))
            if revenue > Decimal("0.0000")
            else None
        )
        dpo_days = (
            str(((ap_balance / cogs) * Decimal(period_days)).quantize(Decimal("0.1")))
            if cogs > Decimal("0.0000")
            else None
        )

        # Business Performance (Commercial & Subledger aggregates)
        so_row = db.execute(
            select(func.count(SalesOrder.id), func.coalesce(func.sum(SalesOrder.total_amount), 0)).where(
                SalesOrder.business_id == business_id,
                SalesOrder.order_date >= start_date,
                SalesOrder.order_date <= end_date,
                SalesOrder.status != "CANCELLED",
            )
        ).one()
        inv_row = db.execute(
            select(func.count(Invoice.id), func.coalesce(func.sum(Invoice.total_amount), 0)).where(
                Invoice.business_id == business_id,
                Invoice.invoice_date >= start_date,
                Invoice.invoice_date <= end_date,
                Invoice.status.notin_([InvoiceStatus.DRAFT.value, InvoiceStatus.VOIDED.value]),
            )
        ).one()
        pipeline_val = _d(
            db.execute(
                select(func.coalesce(func.sum(CustomerQuotation.total_amount), 0)).where(
                    CustomerQuotation.business_id == business_id,
                    CustomerQuotation.status.in_(["APPROVED", "ACCEPTED"]),
                )
            ).scalar_one()
        )
        po_commit_val = _d(
            db.execute(
                select(func.coalesce(func.sum(PurchaseOrder.total_amount), 0)).where(
                    PurchaseOrder.business_id == business_id,
                    PurchaseOrder.status.in_(["APPROVED", "PARTIALLY_RECEIVED"]),
                )
            ).scalar_one()
        )

        top_customers = db.execute(
            select(Customer.id, Customer.name, func.coalesce(func.sum(Invoice.total_amount), 0).label("tot"))
            .join(Invoice, Invoice.customer_id == Customer.id)
            .where(
                Invoice.business_id == business_id,
                Invoice.status.notin_([InvoiceStatus.DRAFT.value, InvoiceStatus.VOIDED.value]),
            )
            .group_by(Customer.id, Customer.name)
            .order_by(func.sum(Invoice.total_amount).desc())
            .limit(5)
        ).all()

        top_suppliers = db.execute(
            select(Supplier.id, Supplier.supplier_name, func.coalesce(func.sum(VendorBill.total_amount), 0).label("tot"))
            .join(VendorBill, VendorBill.supplier_id == Supplier.id)
            .where(
                VendorBill.business_id == business_id,
                VendorBill.status.notin_([BillStatus.DRAFT.value, BillStatus.VOIDED.value]),
            )
            .group_by(Supplier.id, Supplier.supplier_name)
            .order_by(func.sum(VendorBill.total_amount).desc())
            .limit(5)
        ).all()

        # Monthly performance trends (from posted GL entries)
        posted_entries = db.execute(
            select(JournalEntry)
            .where(
                JournalEntry.business_id == business_id,
                JournalEntry.status == JournalEntryStatus.POSTED.value,
                JournalEntry.accounting_date >= start_date,
                JournalEntry.accounting_date <= end_date,
            )
            .order_by(JournalEntry.accounting_date.asc())
        ).scalars().all()
        monthly_map: dict[str, dict[str, Decimal]] = {}
        for je in posted_entries:
            ym = je.accounting_date.strftime("%Y-%m")
            bucket = monthly_map.setdefault(
                ym, {"revenue": Decimal("0.0000"), "expenses": Decimal("0.0000"), "cash_net": Decimal("0.0000")}
            )
            for ln in je.lines:
                if ln.account.account_type == "REVENUE":
                    bucket["revenue"] += (ln.credit_amount - ln.debit_amount)
                elif ln.account.account_type == "EXPENSE":
                    bucket["expenses"] += (ln.debit_amount - ln.credit_amount)
                elif ln.account.account_subtype == AccountSubtype.CASH_AND_EQUIVALENTS.value:
                    bucket["cash_net"] += (ln.debit_amount - ln.credit_amount)

        monthly_trends = [
            {
                "month": ym,
                "revenue": str(v["revenue"].quantize(Decimal("0.0001"))),
                "expenses": str(v["expenses"].quantize(Decimal("0.0001"))),
                "net_profit": str((v["revenue"] - v["expenses"]).quantize(Decimal("0.0001"))),
                "net_cash_movement": str(v["cash_net"].quantize(Decimal("0.0001"))),
            }
            for ym, v in sorted(monthly_map.items())
        ]

        # Management Attention & Forecast (30-day open AR/AP schedule)
        overdue_ar_row = db.execute(
            select(func.count(Invoice.id), func.coalesce(func.sum(Invoice.balance_due), 0)).where(
                Invoice.business_id == business_id,
                Invoice.due_date < end_date,
                Invoice.balance_due > 0,
                Invoice.status.in_([
                    InvoiceStatus.ISSUED.value,
                    InvoiceStatus.OVERDUE.value,
                    InvoiceStatus.PARTIALLY_PAID.value,
                ]),
            )
        ).one()
        upcoming_ap_row = db.execute(
            select(func.count(VendorBill.id), func.coalesce(func.sum(VendorBill.balance_due), 0)).where(
                VendorBill.business_id == business_id,
                VendorBill.due_date <= end_date + timedelta(days=14),
                VendorBill.balance_due > 0,
                VendorBill.status.in_([BillStatus.APPROVED.value, BillStatus.PARTIALLY_PAID.value]),
            )
        ).one()
        unrecon_row = db.execute(
            select(func.count(BankStatementTransaction.id), func.coalesce(func.sum(BankStatementTransaction.amount), 0)).where(
                BankStatementTransaction.business_id == business_id,
                BankStatementTransaction.reconciliation_status == BankReconciliationStatus.UNMATCHED.value,
            )
        ).one()

        # Check latest approved budget for overruns
        latest_budget = db.execute(
            select(FinancialBudget)
            .where(FinancialBudget.business_id == business_id, FinancialBudget.status == "APPROVED")
            .order_by(FinancialBudget.fiscal_year.desc(), FinancialBudget.version.desc())
        ).scalars().first()
        budget_summary = None
        if latest_budget:
            var_rep = FPABudgetingService.compute_budget_variance(
                db, business_id, latest_budget.id, start_date, end_date
            )
            budget_summary = var_rep.to_dict()

        data_quality = cls.evaluate_data_quality(db, business_id, as_of_date=end_date)

        attention_items: list[dict[str, Any]] = []
        if int(overdue_ar_row[0]) > 0:
            attention_items.append({
                "severity": "HIGH",
                "category": "OVERDUE_RECEIVABLES",
                "message": f"{overdue_ar_row[0]} overdue invoice(s) totaling {currency} {_d(overdue_ar_row[1])}.",
                "drill_down_tab": "invoices",
            })
        if int(upcoming_ap_row[0]) > 0:
            attention_items.append({
                "severity": "MEDIUM",
                "category": "UPCOMING_PAYABLES",
                "message": f"{upcoming_ap_row[0]} supplier bill(s) due within 14 days totaling {currency} {_d(upcoming_ap_row[1])}.",
                "drill_down_tab": "payables",
            })
        if cash_balance < _d(upcoming_ap_row[1]):
            attention_items.append({
                "severity": "HIGH",
                "category": "CASH_FLOW_PRESSURE",
                "message": f"Cash balance ({currency} {cash_balance}) is below upcoming 14-day payables ({currency} {_d(upcoming_ap_row[1])}).",
                "drill_down_tab": "bank_reconciliation",
            })
        if int(unrecon_row[0]) > 0:
            attention_items.append({
                "severity": "MEDIUM",
                "category": "UNRECONCILED_BANK",
                "message": f"{unrecon_row[0]} unmatched bank statement transaction(s).",
                "drill_down_tab": "bank_reconciliation",
            })
        if data_quality["overall_status"] != "PASS":
            attention_items.append({
                "severity": "HIGH" if data_quality["overall_status"] == "FAIL" else "LOW",
                "category": "DATA_QUALITY",
                "message": f"Data quality status is {data_quality['overall_status']}.",
                "drill_down_tab": "management_intelligence",
            })

        expected_inflows = _d(
            db.execute(
                select(func.coalesce(func.sum(Invoice.balance_due), 0)).where(
                    Invoice.business_id == business_id,
                    Invoice.balance_due > 0,
                    Invoice.status.in_([
                        InvoiceStatus.ISSUED.value,
                        InvoiceStatus.OVERDUE.value,
                        InvoiceStatus.PARTIALLY_PAID.value,
                    ]),
                )
            ).scalar_one()
        )
        expected_outflows = _d(
            db.execute(
                select(func.coalesce(func.sum(VendorBill.balance_due), 0)).where(
                    VendorBill.business_id == business_id,
                    VendorBill.balance_due > 0,
                    VendorBill.status.in_([BillStatus.APPROVED.value, BillStatus.PARTIALLY_PAID.value]),
                )
            ).scalar_one()
        )
        has_history = len(posted_entries) > 0
        forecast_block = {
            "status": "AVAILABLE" if has_history else "UNAVAILABLE",
            "reason": None if has_history else "No posted GL history in period; projection unavailable.",
            "horizon_days": 30,
            "current_cash_actual": str(cash_balance),
            "expected_ar_receipts": str(expected_inflows),
            "expected_ap_payments": str(expected_outflows),
            "projected_cash_position": str((cash_balance + expected_inflows - expected_outflows).quantize(Decimal("0.0001"))),
            "assumptions": [
                "Expected inflows equal current open issued/overdue/partially-paid AR invoice balances.",
                "Expected outflows equal current open approved/partially-paid AP vendor bill balances.",
                "Zero external LLM or stochastic extrapolation used.",
            ],
        }

        return {
            "business_id": business_id,
            "currency": currency,
            "period": {"start_date": start_date.isoformat(), "end_date": end_date.isoformat()},
            "financial_overview": {
                "revenue": str(revenue),
                "cost_of_sales": str(cogs),
                "gross_profit": str(gross_profit),
                "gross_margin_pct": _safe_pct(gross_profit, revenue),
                "operating_expenses": str(opex),
                "operating_profit": str(operating_profit),
                "operating_margin_pct": _safe_pct(operating_profit, revenue),
                "net_profit": str(net_profit),
                "net_margin_pct": _safe_pct(net_profit, revenue),
                "total_assets": str(total_assets),
                "current_assets": str(current_assets),
                "total_liabilities": str(total_liabilities),
                "current_liabilities": str(current_liabilities),
                "equity": str(equity),
                "cash_and_bank": str(cash_balance),
                "accounts_receivable": str(ar_balance),
                "accounts_payable": str(ap_balance),
                "customer_advances_2150": str(cust_adv_balance),
                "vendor_prepayments_1310": str(vendor_pp_balance),
                "working_capital": str(working_capital),
                "current_ratio": _safe_ratio(current_assets, current_liabilities),
                "quick_ratio": _safe_ratio(cash_balance + ar_balance, current_liabilities),
                "operating_cash_flow": cf.get("cash_flows_from_operating_activities", {}).get(
                    "net_cash_from_operating_activities", "0.0000"
                ),
            },
            "business_performance": {
                "sales_orders_count": int(so_row[0]),
                "sales_orders_total": str(_d(so_row[1])),
                "invoiced_sales_count": int(inv_row[0]),
                "invoiced_sales_total": str(_d(inv_row[1])),
                "sales_pipeline_total": str(pipeline_val),
                "purchase_commitments_total": str(po_commit_val),
                "top_customers": [{"customer_id": r[0], "name": r[1], "total": str(_d(r[2]))} for r in top_customers],
                "top_suppliers": [{"supplier_id": r[0], "name": r[1], "total": str(_d(r[2]))} for r in top_suppliers],
                "monthly_trends": monthly_trends,
            },
            "working_capital_metrics": {
                "dso_days": dso_days,
                "dpo_days": dpo_days,
                "overdue_ar_count": int(overdue_ar_row[0]),
                "overdue_ar_amount": str(_d(overdue_ar_row[1])),
                "upcoming_ap_count": int(upcoming_ap_row[0]),
                "upcoming_ap_amount": str(_d(upcoming_ap_row[1])),
            },
            "management_attention": attention_items,
            "budget_variance_summary": budget_summary,
            "cash_forecast": forecast_block,
            "data_quality": data_quality,
        }

    @classmethod
    def get_kpi_catalogue(
        cls,
        db: Session,
        business_id: str,
        *,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        summary = cls.get_management_summary(db, business_id, start_date=start_date, end_date=end_date)
        fo = summary["financial_overview"]
        wc = summary["working_capital_metrics"]
        currency = summary["currency"]

        kpis = [
            {
                "code": "GROSS_PROFIT_MARGIN",
                "name": "Gross Profit Margin",
                "business_meaning": "Percentage of net revenue retained after direct cost of goods sold.",
                "formula": "(Gross Profit / Net Revenue) * 100",
                "source": "finance_journal_lines JOIN finance_accounts (REVENUE 4000s, COGS 5000s)",
                "frequency": "Monthly / Custom Range",
                "currency_treatment": "Percentage (from base currency GL)",
                "scope": business_id,
                "freshness": "Real-time on posted GL journals",
                "limitations": "Unavailable (null) when Net Revenue == 0.",
                "drill_down": "financial_statements",
                "value": fo["gross_margin_pct"],
                "unit": "%",
            },
            {
                "code": "NET_PROFIT_MARGIN",
                "name": "Net Profit Margin",
                "business_meaning": "Percentage of net revenue remaining after all expenses and taxes.",
                "formula": "(Net Profit / Net Revenue) * 100",
                "source": "FinancialStatementService.generate_income_statement",
                "frequency": "Monthly / Custom Range",
                "currency_treatment": "Percentage",
                "scope": business_id,
                "freshness": "Real-time on posted GL journals",
                "limitations": "Unavailable (null) when Net Revenue == 0.",
                "drill_down": "financial_statements",
                "value": fo["net_margin_pct"],
                "unit": "%",
            },
            {
                "code": "OPERATING_EXPENSE_RATIO",
                "name": "Operating Expense Ratio",
                "business_meaning": "Operating expenses as a percentage of net revenue.",
                "formula": "(Operating Expenses / Net Revenue) * 100",
                "source": "finance_journal_lines (OpEx 6000s) / Net Revenue",
                "frequency": "Monthly / Custom Range",
                "currency_treatment": "Percentage",
                "scope": business_id,
                "freshness": "Real-time on posted GL journals",
                "limitations": "Unavailable (null) when Net Revenue == 0.",
                "drill_down": "financial_statements",
                "value": _safe_pct(_d(fo["operating_expenses"]), _d(fo["revenue"])),
                "unit": "%",
            },
            {
                "code": "WORKING_CAPITAL",
                "name": "Net Working Capital",
                "business_meaning": "Short-term liquidity cushion available for operations.",
                "formula": "Total Current Assets - Total Current Liabilities",
                "source": "FinancialStatementService.generate_balance_sheet",
                "frequency": "As-of Date",
                "currency_treatment": currency,
                "scope": business_id,
                "freshness": "Real-time on posted GL journals",
                "limitations": "Excludes unposted DRAFT invoices/bills.",
                "drill_down": "financial_statements",
                "value": fo["working_capital"],
                "unit": currency,
            },
            {
                "code": "CURRENT_RATIO",
                "name": "Current Ratio",
                "business_meaning": "Ability to cover short-term liabilities with current assets.",
                "formula": "Total Current Assets / Total Current Liabilities",
                "source": "Balance Sheet Current Assets & Current Liabilities",
                "frequency": "As-of Date",
                "currency_treatment": "Ratio",
                "scope": business_id,
                "freshness": "Real-time on posted GL journals",
                "limitations": "Unavailable (null) when Current Liabilities == 0.",
                "drill_down": "financial_statements",
                "value": fo["current_ratio"],
                "unit": "x",
            },
            {
                "code": "QUICK_RATIO",
                "name": "Quick Ratio",
                "business_meaning": "Immediate liquidity using cash and receivables only.",
                "formula": "(Cash & Bank + Accounts Receivable) / Total Current Liabilities",
                "source": "GL Cash (CASH_AND_EQUIVALENTS) + AR (1100) / Current Liabilities",
                "frequency": "As-of Date",
                "currency_treatment": "Ratio",
                "scope": business_id,
                "freshness": "Real-time on posted GL journals",
                "limitations": "Unavailable (null) when Current Liabilities == 0.",
                "drill_down": "bank_reconciliation",
                "value": fo["quick_ratio"],
                "unit": "x",
            },
            {
                "code": "DSO_DAYS",
                "name": "Days Sales Outstanding (DSO)",
                "business_meaning": "Average days required to collect customer receivables.",
                "formula": "(Accounts Receivable / Net Revenue) * Period Days",
                "source": "GL 1100 AR / Net Revenue",
                "frequency": "Period",
                "currency_treatment": "Days",
                "scope": business_id,
                "freshness": "Real-time on posted GL journals",
                "limitations": "Unavailable (null) when Net Revenue == 0.",
                "drill_down": "invoices",
                "value": wc["dso_days"],
                "unit": "days",
            },
            {
                "code": "DPO_DAYS",
                "name": "Days Payable Outstanding (DPO)",
                "business_meaning": "Average days taken to pay supplier obligations.",
                "formula": "(Accounts Payable / Cost of Sales) * Period Days",
                "source": "GL 2010 AP / COGS",
                "frequency": "Period",
                "currency_treatment": "Days",
                "scope": business_id,
                "freshness": "Real-time on posted GL journals",
                "limitations": "Unavailable (null) when COGS == 0.",
                "drill_down": "payables",
                "value": wc["dpo_days"],
                "unit": "days",
            },
            {
                "code": "CASH_AND_BANK",
                "name": "Cash & Bank Position",
                "business_meaning": "Total posted cash and bank balances across all cash GL accounts.",
                "formula": "SUM(Debit - Credit) for CASH_AND_EQUIVALENTS accounts",
                "source": "finance_journal_lines + finance_accounts",
                "frequency": "As-of Date",
                "currency_treatment": currency,
                "scope": business_id,
                "freshness": "Real-time on posted GL journals",
                "limitations": "Unreconciled bank lines surfaced separately.",
                "drill_down": "bank_reconciliation",
                "value": fo["cash_and_bank"],
                "unit": currency,
            },
            {
                "code": "OVERDUE_AR",
                "name": "Overdue Receivables",
                "business_meaning": "Total unpaid balance on issued invoices past due_date.",
                "formula": "SUM(balance_due) WHERE due_date < as_of_date AND balance_due > 0",
                "source": "finance_invoices",
                "frequency": "Real-time",
                "currency_treatment": currency,
                "scope": business_id,
                "freshness": "Real-time",
                "limitations": "Excludes DRAFT and VOIDED invoices.",
                "drill_down": "invoices",
                "value": wc["overdue_ar_amount"],
                "unit": currency,
            },
        ]
        return {
            "business_id": business_id,
            "currency": currency,
            "period": summary["period"],
            "kpis": kpis,
        }
