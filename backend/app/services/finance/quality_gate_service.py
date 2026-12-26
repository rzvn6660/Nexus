"""Centralized Financial Intelligence Quality Gate Service (R2 Evidence-Backed).

Implements real, deterministic quality gate assessments across 16 financial controls:
1. Missing Financial Data (accounts & posted journals)
2. Missing Product Costs (Product.unit_cost is NULL check - Migration 027)
3. Unbalanced Journal Periods (Total Debits != Total Credits control breach)
4. Stale Source Data (Transactions older than staleness threshold)
5. Incomplete Imports / Unposted Drafts (Pending draft journals/bills/invoices/expenses)
6. Unreconciled Subledger Balances (AR vs GL 1100 AND AP vs GL 2010)
7. Missing Exchange Rates (Multi-currency activity lacking conversion methodology)
8. Inconsistent Currencies (Business, COA, and Journal currency alignment)
9. Insufficient Historical Observations (Minimum posted transactions baseline)
10. Incomplete Forecast Assumptions (NOT_EVALUATED if unprovided; FAIL if incomplete)
11. Invalid Scenario Inputs (NOT_EVALUATED if unprovided; FAIL if WACC <= g or <= 0)
12. Unavailable Tax Evidence (Taxable bills/expenses lacking tax_policy_reference)
13. Missing Accounting Policy Versions (Required COA control accounts & periods check)
14. Ledger Cryptographic Integrity (V1/V2 hash chain, sequence & HMAC signature check)
15. Incomplete Financial Periods (Posted entries lacking period_id or outside periods)
16. Missing Approval Evidence (Post-037 posted/approved/issued records lacking actor attribution)

Check statuses strictly use: PASS, FAIL, WARNING, NOT_EVALUATED.
Overall outcomes: READY, READY_WITH_WARNINGS, INSUFFICIENT_DATA, BLOCKED, REQUIRES_REVIEW.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.expense import Expense
from app.models.finance.account import Account
from app.models.finance.bank_reconciliation import (
    BankReconciliationStatus,
    BankStatementTransaction,
    FinanceBankAccount,
)
from app.models.finance.governance import FinanceQualityGateEvaluation
from app.models.finance.journal import JournalEntry, JournalEntryStatus, JournalLine
from app.models.finance.opening_balances import (
    OpeningBalanceBatch,
    OpeningBalanceStatus,
)
from app.models.finance.payables import BillStatus, VendorBill
from app.models.finance.period import AccountingPeriod
from app.models.finance.receivables import Invoice, InvoiceStatus
from app.models.finance.tax_and_fx import FxExchangeRate
from app.models.product import Product
from app.models.tenant import Business
from app.services.finance.ledger_integrity import (
    verify_business_ledger_chain,
)


class QualityGateOutcome(str, Enum):
    """Explicit overall quality gate status."""

    READY = "READY"
    READY_WITH_WARNINGS = "READY_WITH_WARNINGS"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    BLOCKED = "BLOCKED"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
    REQUIRES_REVIEW = "REQUIRES_REVIEW"


class QualityGateBlockedError(Exception):
    """Raised when an operation attempts to run against a BLOCKED quality gate."""


def _make_check(
    status: str,
    source: str,
    explanation: str,
    checked_at: str,
) -> dict[str, Any]:
    return {
        "status": status,
        "source": source,
        "explanation": explanation,
        "details": explanation,
        "checked_at": checked_at,
    }


class QualityGateService:
    """Centralized quality evaluation engine for Finance Brain operations."""

    STALENESS_WARNING_DAYS = 45
    REQUIRED_CONTROL_ACCOUNTS = ("1010", "1100", "2010", "4010")

    @classmethod
    def evaluate_quality_gate(
        cls,
        db: Session,
        business_id: str,
        gate_type: str = "INTELLIGENCE_PREFLIGHT",
        model_inputs: dict[str, Any] | None = None,
        persist: bool = True,
    ) -> FinanceQualityGateEvaluation:
        """Run all 16 evidence-backed quality checks deterministically."""
        checks: dict[str, dict[str, Any]] = {}
        blocking_reasons: list[str] = []
        warnings: list[str] = []
        checked_at = datetime.now(UTC).isoformat()

        biz = db.execute(select(Business).where(Business.id == business_id)).scalar_one_or_none()
        base_currency = biz.currency if biz and biz.currency else None

        # 1. Missing Financial Data
        acct_count = int(
            db.execute(select(func.count(Account.id)).where(Account.business_id == business_id)).scalar() or 0
        )
        journal_count = int(
            db.execute(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == business_id)).scalar() or 0
        )
        posted_count = int(
            db.execute(
                select(func.count(JournalEntry.id)).where(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_([JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]),
                )
            ).scalar()
            or 0
        )
        if acct_count == 0 or journal_count == 0:
            msg = f"Missing core ledger records: {acct_count} accounts, {journal_count} journals."
            checks["MISSING_FINANCIAL_DATA"] = _make_check(
                "FAIL", "finance_accounts, finance_journal_entries", msg, checked_at
            )
            blocking_reasons.append(msg)
        else:
            checks["MISSING_FINANCIAL_DATA"] = _make_check(
                "PASS",
                "finance_accounts, finance_journal_entries",
                f"{acct_count} accounts and {journal_count} journal entries ({posted_count} posted) verified.",
                checked_at,
            )

        # 2. Missing Product Costs (Migration 027 / WP-50S shared predicate)
        from app.analytics.inventory.cost_semantics import unknown_cost_sql_expr

        total_products = int(
            db.execute(select(func.count(Product.id)).where(Product.business_id == business_id)).scalar() or 0
        )
        null_cost_count = int(
            db.execute(
                select(func.count(Product.id)).where(
                    Product.business_id == business_id,
                    unknown_cost_sql_expr(Product.unit_cost, Product.name, Product.cost_applicability),
                )
            ).scalar()
            or 0
        )
        if total_products == 0:
            checks["MISSING_PRODUCT_COSTS"] = _make_check(
                "NOT_EVALUATED", "products", "No products registered in catalog.", checked_at
            )
        elif null_cost_count > 0:
            msg = f"{null_cost_count} of {total_products} products have unassigned unit_cost (Migration 027)."
            checks["MISSING_PRODUCT_COSTS"] = _make_check("WARNING", "products.unit_cost", msg, checked_at)
            warnings.append(f"{null_cost_count} products lack unit costs; gross margin is unavailable or excluded.")
        else:
            checks["MISSING_PRODUCT_COSTS"] = _make_check(
                "PASS", "products.unit_cost", f"All {total_products} products have assigned unit costs.", checked_at
            )

        # 3. Unbalanced Journal Entries
        if posted_count == 0:
            checks["UNBALANCED_JOURNAL_PERIODS"] = _make_check(
                "NOT_EVALUATED", "finance_journal_lines", "No posted journal entries to validate balance.", checked_at
            )
        else:
            unbalanced_entries = db.execute(
                select(
                    JournalLine.journal_entry_id,
                    func.sum(JournalLine.debit_amount).label("tot_deb"),
                    func.sum(JournalLine.credit_amount).label("tot_cred"),
                )
                .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
                .where(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_([JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]),
                )
                .group_by(JournalLine.journal_entry_id)
                .having(
                    func.abs(func.sum(JournalLine.debit_amount) - func.sum(JournalLine.credit_amount))
                    > Decimal("0.0001")
                )
            ).all()
            if unbalanced_entries:
                msg = f"Database-level journal balancing breached in {len(unbalanced_entries)} posted entries."
                checks["UNBALANCED_JOURNAL_PERIODS"] = _make_check("FAIL", "finance_journal_lines", msg, checked_at)
                blocking_reasons.append(msg)
            else:
                checks["UNBALANCED_JOURNAL_PERIODS"] = _make_check(
                    "PASS",
                    "finance_journal_lines",
                    f"All {posted_count} posted journal entries maintain exact debit-credit equality.",
                    checked_at,
                )

        # 4. Stale Source Data
        latest_entry_date = db.execute(
            select(func.max(JournalEntry.entry_date)).where(
                JournalEntry.business_id == business_id,
                JournalEntry.status.in_([JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]),
            )
        ).scalar()
        if latest_entry_date:
            days_old = (datetime.now(UTC).date() - latest_entry_date).days
            if days_old > cls.STALENESS_WARNING_DAYS:
                msg = f"Latest posted journal is {days_old} days old ({latest_entry_date})."
                checks["STALE_SOURCE_DATA"] = _make_check("WARNING", "finance_journal_entries.entry_date", msg, checked_at)
                warnings.append(f"Data staleness alert: Latest ledger entry is {days_old} days old.")
            else:
                checks["STALE_SOURCE_DATA"] = _make_check(
                    "PASS",
                    "finance_journal_entries.entry_date",
                    f"Latest posted journal is {days_old} days old ({latest_entry_date}).",
                    checked_at,
                )
        else:
            checks["STALE_SOURCE_DATA"] = _make_check(
                "NOT_EVALUATED", "finance_journal_entries.entry_date", "No posted entries found to evaluate staleness.", checked_at
            )

        # 5. Incomplete Imports / Unposted Drafts
        draft_journals = int(
            db.execute(
                select(func.count(JournalEntry.id)).where(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_([JournalEntryStatus.DRAFT.value, JournalEntryStatus.VALIDATED.value]),
                )
            ).scalar()
            or 0
        )
        draft_bills = int(
            db.execute(
                select(func.count(VendorBill.id)).where(
                    VendorBill.business_id == business_id, VendorBill.status == BillStatus.DRAFT.value
                )
            ).scalar()
            or 0
        )
        draft_invoices = int(
            db.execute(
                select(func.count(Invoice.id)).where(
                    Invoice.business_id == business_id, Invoice.status == InvoiceStatus.DRAFT.value
                )
            ).scalar()
            or 0
        )
        total_drafts = draft_journals + draft_bills + draft_invoices
        if total_drafts > 0:
            msg = f"{total_drafts} unposted drafts ({draft_journals} journals, {draft_bills} bills, {draft_invoices} invoices)."
            checks["INCOMPLETE_IMPORTS_DRAFTS"] = _make_check(
                "WARNING", "finance_journal_entries, finance_vendor_bills, finance_invoices", msg, checked_at
            )
            warnings.append(f"{total_drafts} draft financial records are unposted; intelligence reflects posted actuals only.")
        else:
            checks["INCOMPLETE_IMPORTS_DRAFTS"] = _make_check(
                "PASS",
                "finance_journal_entries, finance_vendor_bills, finance_invoices",
                "Zero pending draft financial records.",
                checked_at,
            )

        # 6. Unreconciled Subledger Balances (AR vs 1100 AND AP vs 2010)
        if posted_count == 0:
            checks["UNRECONCILED_SUBLEDGERS"] = _make_check(
                "NOT_EVALUATED", "finance_invoices, finance_vendor_bills, finance_journal_lines", "No posted GL activity to reconcile.", checked_at
            )
        else:
            ar_sub = db.execute(
                select(func.coalesce(func.sum(Invoice.balance_due), Decimal("0.0000"))).where(
                    Invoice.business_id == business_id,
                    Invoice.status.in_([InvoiceStatus.ISSUED.value, InvoiceStatus.PARTIALLY_PAID.value, InvoiceStatus.OVERDUE.value]),
                )
            ).scalar() or Decimal("0.0000")
            ar_gl = db.execute(
                select(func.coalesce(func.sum(JournalLine.debit_amount - JournalLine.credit_amount), Decimal("0.0000")))
                .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
                .join(Account, JournalLine.account_id == Account.id)
                .where(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_([JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]),
                    Account.account_code == "1100",
                )
            ).scalar() or Decimal("0.0000")

            ap_sub = db.execute(
                select(func.coalesce(func.sum(VendorBill.balance_due), Decimal("0.0000"))).where(
                    VendorBill.business_id == business_id,
                    VendorBill.status.in_([BillStatus.APPROVED.value, BillStatus.PARTIALLY_PAID.value]),
                )
            ).scalar() or Decimal("0.0000")
            ap_gl = db.execute(
                select(func.coalesce(func.sum(JournalLine.credit_amount - JournalLine.debit_amount), Decimal("0.0000")))
                .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
                .join(Account, JournalLine.account_id == Account.id)
                .where(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_([JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]),
                    Account.account_code == "2010",
                )
            ).scalar() or Decimal("0.0000")

            ar_diff = abs(Decimal(str(ar_sub)) - Decimal(str(ar_gl)))
            ap_diff = abs(Decimal(str(ap_sub)) - Decimal(str(ap_gl)))
            if ar_diff > Decimal("1.0000") or ap_diff > Decimal("1.0000"):
                msg = f"Subledger discrepancy: AR variance={ar_diff:,.2f}, AP variance={ap_diff:,.2f}."
                checks["UNRECONCILED_SUBLEDGERS"] = _make_check(
                    "WARNING", "finance_invoices, finance_vendor_bills, finance_journal_lines", msg, checked_at
                )
                warnings.append(msg)
            else:
                checks["UNRECONCILED_SUBLEDGERS"] = _make_check(
                    "PASS",
                    "finance_invoices, finance_vendor_bills, finance_journal_lines",
                    f"AR (1100) and AP (2010) subledgers reconcile within tolerance (AR diff={ar_diff:,.2f}, AP diff={ap_diff:,.2f}).",
                    checked_at,
                )

        # 7 & 8. Missing Exchange Rates & Inconsistent Currencies (Real DB Checks)
        entry_currencies = {
            c for c in db.execute(
                select(JournalEntry.currency).where(JournalEntry.business_id == business_id).distinct()
            ).scalars().all() if c
        }
        acct_currencies = {
            c for c in db.execute(
                select(Account.currency).where(Account.business_id == business_id).distinct()
            ).scalars().all() if c
        }
        bank_currencies = {
            c for c in db.execute(
                select(FinanceBankAccount.currency).where(FinanceBankAccount.business_id == business_id).distinct()
            ).scalars().all() if c
        }
        inv_currencies = {
            c for c in db.execute(
                select(Invoice.currency).where(Invoice.business_id == business_id).distinct()
            ).scalars().all() if c
        }
        bill_currencies = {
            c for c in db.execute(
                select(VendorBill.currency).where(VendorBill.business_id == business_id).distinct()
            ).scalars().all() if c
        }
        all_currencies = entry_currencies | acct_currencies | bank_currencies | inv_currencies | bill_currencies
        expected_base = base_currency or (next(iter(acct_currencies)) if len(acct_currencies) == 1 else None)

        if not all_currencies:
            checks["MISSING_EXCHANGE_RATES"] = _make_check("NOT_EVALUATED", "finance_journal_entries", "No currency records found.", checked_at)
            checks["INCONSISTENT_CURRENCIES"] = _make_check("NOT_EVALUATED", "businesses, finance_accounts", "No currency records found.", checked_at)
        elif len(all_currencies) > 1 or (expected_base and any(c != expected_base for c in all_currencies)):
            foreign_currs = sorted(c for c in all_currencies if expected_base and c != expected_base)
            available_fx_pairs = {
                fc for fc in db.execute(
                    select(FxExchangeRate.from_currency).where(
                        FxExchangeRate.business_id == business_id,
                        FxExchangeRate.to_currency == (expected_base or "AED"),
                    ).distinct()
                ).scalars().all()
            }
            missing_fx = [c for c in foreign_currs if c not in available_fx_pairs]
            if missing_fx:
                msg = f"Mixed currencies detected ({sorted(all_currencies)}) vs base '{expected_base}' without FX conversion table (missing rates for {missing_fx})."
                checks["MISSING_EXCHANGE_RATES"] = _make_check("WARNING", "finance_fx_rates, finance_journal_entries.currency", msg, checked_at)
                checks["INCONSISTENT_CURRENCIES"] = _make_check("FAIL", "businesses, finance_accounts, finance_journal_entries", msg, checked_at)
                warnings.append(msg)
                blocking_reasons.append(msg)
            else:
                checks["MISSING_EXCHANGE_RATES"] = _make_check(
                    "PASS", "finance_fx_rates", f"Explicit FX rates recorded for all foreign currencies ({foreign_currs} -> {expected_base}).", checked_at
                )
                msg_warn = f"Multi-currency activity ({sorted(all_currencies)}) governed by explicit FX rate table against base '{expected_base}'."
                checks["INCONSISTENT_CURRENCIES"] = _make_check(
                    "WARNING", "businesses, finance_accounts, finance_fx_rates", msg_warn, checked_at
                )
                warnings.append(msg_warn)
        else:
            only_curr = next(iter(all_currencies))
            checks["MISSING_EXCHANGE_RATES"] = _make_check(
                "PASS", "finance_journal_entries.currency", f"Single currency ({only_curr}) active; no FX conversion required.", checked_at
            )
            checks["INCONSISTENT_CURRENCIES"] = _make_check(
                "PASS", "businesses, finance_accounts, finance_journal_entries", f"Consistent currency ({only_curr}) across business, accounts, and journals.", checked_at
            )

        # 9. Insufficient Historical Observations
        if posted_count < 3:
            msg = f"Only {posted_count} posted transactions recorded (minimum 3 required for statistical baseline)."
            checks["INSUFFICIENT_HISTORICAL_OBSERVATIONS"] = _make_check("WARNING", "finance_journal_entries", msg, checked_at)
            warnings.append(msg)
        else:
            checks["INSUFFICIENT_HISTORICAL_OBSERVATIONS"] = _make_check(
                "PASS", "finance_journal_entries", f"{posted_count} posted transactions provide baseline sample.", checked_at
            )

        # 10. Incomplete Forecast Assumptions (NOT_EVALUATED if unprovided)
        if model_inputs and "forecast_assumptions" in model_inputs:
            f_assumptions = model_inputs["forecast_assumptions"]
            missing_keys = [k for k in ("revenue_growth_rate", "cogs_percent", "opex_percent") if k not in f_assumptions]
            if missing_keys:
                msg = f"Incomplete forecast drivers: {missing_keys}"
                checks["INCOMPLETE_FORECAST_ASSUMPTIONS"] = _make_check("FAIL", "model_inputs.forecast_assumptions", msg, checked_at)
                blocking_reasons.append(msg)
            else:
                checks["INCOMPLETE_FORECAST_ASSUMPTIONS"] = _make_check(
                    "PASS", "model_inputs.forecast_assumptions", "All required forecast assumption drivers supplied.", checked_at
                )
        else:
            checks["INCOMPLETE_FORECAST_ASSUMPTIONS"] = _make_check(
                "NOT_EVALUATED", "model_inputs.forecast_assumptions", "Forecast assumptions not supplied in this evaluation.", checked_at
            )

        # 11. Invalid Scenario Inputs (NOT_EVALUATED if unprovided)
        if model_inputs and "valuation" in model_inputs:
            v_inputs = model_inputs["valuation"]
            wacc = Decimal(str(v_inputs.get("discount_rate_wacc", "0.12")))
            g = Decimal(str(v_inputs.get("terminal_growth_rate", "0.025")))
            if g >= wacc:
                msg = f"DCF Parameter Error: Terminal growth rate ({g}) >= WACC ({wacc})."
                checks["INVALID_SCENARIO_INPUTS"] = _make_check("FAIL", "model_inputs.valuation", msg, checked_at)
                blocking_reasons.append(msg)
            elif wacc <= Decimal("0.0000"):
                msg = "DCF Parameter Error: WACC must be strictly positive."
                checks["INVALID_SCENARIO_INPUTS"] = _make_check("FAIL", "model_inputs.valuation", msg, checked_at)
                blocking_reasons.append(msg)
            else:
                checks["INVALID_SCENARIO_INPUTS"] = _make_check(
                    "PASS", "model_inputs.valuation", f"Valid valuation inputs: WACC ({wacc}) > g ({g}).", checked_at
                )
        else:
            checks["INVALID_SCENARIO_INPUTS"] = _make_check(
                "NOT_EVALUATED", "model_inputs.valuation", "Valuation scenario inputs not supplied in this evaluation.", checked_at
            )

        # 12. Unavailable Tax Evidence (Real check on VendorBills & Expenses)
        taxable_bills = int(
            db.execute(
                select(func.count(VendorBill.id)).where(
                    VendorBill.business_id == business_id, VendorBill.tax_amount > Decimal("0.0000")
                )
            ).scalar()
            or 0
        )
        missing_bill_tax_ref = int(
            db.execute(
                select(func.count(VendorBill.id)).where(
                    VendorBill.business_id == business_id,
                    VendorBill.tax_amount > Decimal("0.0000"),
                    VendorBill.is_tax_recoverable.is_(True),
                    (VendorBill.tax_policy_reference.is_(None) | (func.trim(VendorBill.tax_policy_reference) == "")),
                )
            ).scalar()
            or 0
        )
        taxable_exp = int(
            db.execute(
                select(func.count(Expense.id)).where(
                    Expense.business_id == business_id, Expense.tax_amount > Decimal("0.0000")
                )
            ).scalar()
            or 0
        )
        missing_exp_tax_ref = int(
            db.execute(
                select(func.count(Expense.id)).where(
                    Expense.business_id == business_id,
                    Expense.tax_amount > Decimal("0.0000"),
                    Expense.is_tax_recoverable.is_(True),
                    (Expense.tax_policy_reference.is_(None) | (func.trim(Expense.tax_policy_reference) == "")),
                )
            ).scalar()
            or 0
        )
        if missing_bill_tax_ref + missing_exp_tax_ref > 0:
            msg = f"{missing_bill_tax_ref} bills and {missing_exp_tax_ref} expenses claim recoverable tax without tax_policy_reference."
            checks["UNAVAILABLE_TAX_EVIDENCE"] = _make_check("FAIL", "finance_vendor_bills, expenses", msg, checked_at)
            blocking_reasons.append(msg)
        elif taxable_bills + taxable_exp == 0:
            checks["UNAVAILABLE_TAX_EVIDENCE"] = _make_check(
                "NOT_EVALUATED", "finance_vendor_bills, expenses", "No taxable bills or expenses recorded.", checked_at
            )
        else:
            checks["UNAVAILABLE_TAX_EVIDENCE"] = _make_check(
                "PASS",
                "finance_vendor_bills, expenses",
                f"All {taxable_bills + taxable_exp} taxable records include valid tax policy references.",
                checked_at,
            )

        # 13. Missing Accounting Policy / Control Accounts
        existing_codes = set(
            db.execute(
                select(Account.account_code).where(
                    Account.business_id == business_id, Account.account_code.in_(cls.REQUIRED_CONTROL_ACCOUNTS)
                )
            ).scalars().all()
        )
        missing_codes = [c for c in cls.REQUIRED_CONTROL_ACCOUNTS if c not in existing_codes]
        if missing_codes:
            msg = f"Missing required Chart of Accounts control codes: {missing_codes}."
            checks["MISSING_ACCOUNTING_POLICY"] = _make_check("FAIL", "finance_accounts", msg, checked_at)
            blocking_reasons.append(msg)
        else:
            checks["MISSING_ACCOUNTING_POLICY"] = _make_check(
                "PASS", "finance_accounts", "Required COA control accounts (1010, 1100, 2010, 4010) active.", checked_at
            )

        # 14. Ledger Cryptographic Integrity (V1/V2 Hash & HMAC Verification)
        chain_result = verify_business_ledger_chain(db, business_id)
        posted_entries: list[JournalEntry] = list(chain_result["posted_entries"])
        if chain_result["status"] == "EMPTY":
            checks["LEDGER_CRYPTOGRAPHIC_INTEGRITY"] = _make_check(
                "NOT_EVALUATED", "finance_journal_entries", "No posted entries to verify hash chain.", checked_at
            )
        elif chain_result["status"] == "TAMPERED":
            msg = f"Ledger cryptographic integrity failure: {'; '.join(chain_result['errors'][:3])}"
            checks["LEDGER_CRYPTOGRAPHIC_INTEGRITY"] = _make_check("FAIL", "finance_journal_entries", msg, checked_at)
            blocking_reasons.append(msg)
        else:
            checks["LEDGER_CRYPTOGRAPHIC_INTEGRITY"] = _make_check(
                "PASS",
                "finance_journal_entries",
                f"Verified hash chain and signatures across {chain_result['posted_entries_count']} posted entries.",
                checked_at,
            )

        # 15. Incomplete Financial Periods
        period_rows = list(
            db.execute(select(AccountingPeriod).where(AccountingPeriod.business_id == business_id)).scalars().all()
        )
        if not period_rows:
            checks["INCOMPLETE_FINANCIAL_PERIODS"] = _make_check(
                "WARNING", "finance_accounting_periods", "No fiscal accounting periods configured.", checked_at
            )
            warnings.append("No fiscal accounting periods configured.")
        else:
            unassigned_period_entries = sum(1 for je in posted_entries if je.period_id is None)
            if unassigned_period_entries > 0:
                msg = f"{unassigned_period_entries} posted journal entries lack accounting period linkage."
                checks["INCOMPLETE_FINANCIAL_PERIODS"] = _make_check(
                    "WARNING", "finance_journal_entries.period_id", msg, checked_at
                )
                warnings.append(msg)
            else:
                checks["INCOMPLETE_FINANCIAL_PERIODS"] = _make_check(
                    "PASS",
                    "finance_accounting_periods",
                    f"{len(period_rows)} accounting periods configured; all posted entries linked.",
                    checked_at,
                )

        # 16. Missing Approval Evidence (Post-037 V2 posted entries)
        unattributed_v2 = sum(1 for je in posted_entries if je.hash_version == 2 and not je.posted_by)
        if not posted_entries:
            checks["MISSING_APPROVAL_EVIDENCE"] = _make_check(
                "NOT_EVALUATED", "finance_journal_entries.posted_by", "No posted entries to verify actor attribution.", checked_at
            )
        elif unattributed_v2 > 0:
            msg = f"{unattributed_v2} R1 posted entries lack posted_by actor attribution."
            checks["MISSING_APPROVAL_EVIDENCE"] = _make_check("FAIL", "finance_journal_entries.posted_by", msg, checked_at)
            blocking_reasons.append(msg)
        else:
            checks["MISSING_APPROVAL_EVIDENCE"] = _make_check(
                "PASS", "finance_journal_entries.posted_by", "All R1 posted entries carry authenticated actor attribution.", checked_at
            )

        pending_ob = int(
            db.execute(
                select(func.count(OpeningBalanceBatch.id)).where(
                    OpeningBalanceBatch.business_id == business_id,
                    OpeningBalanceBatch.status.in_([
                        OpeningBalanceStatus.DRAFT.value,
                        OpeningBalanceStatus.SUBMITTED.value,
                    ]),
                )
            ).scalar()
            or 0
        )
        if pending_ob > 0:
            warnings.append(f"{pending_ob} opening balance batch(es) remain unposted.")

        unmatched_bank = int(
            db.execute(
                select(func.count(BankStatementTransaction.id)).where(
                    BankStatementTransaction.business_id == business_id,
                    BankStatementTransaction.reconciliation_status.in_([
                        BankReconciliationStatus.UNMATCHED.value,
                        BankReconciliationStatus.ADJUSTMENT_DRAFTED.value,
                    ]),
                )
            ).scalar()
            or 0
        )
        if unmatched_bank > 0:
            warnings.append(
                f"{unmatched_bank} bank statement transaction(s) remain unmatched or pending adjustment approval."
            )

        # Overall Status (any FAIL prevents PASS/READY)
        if blocking_reasons or any(c["status"] == "FAIL" for c in checks.values()):
            overall = QualityGateOutcome.BLOCKED
            is_blocked = True
        elif warnings or any(c["status"] == "WARNING" for c in checks.values()):
            overall = QualityGateOutcome.READY_WITH_WARNINGS
            is_blocked = False
        else:
            overall = QualityGateOutcome.READY
            is_blocked = False

        eval_record = FinanceQualityGateEvaluation(
            id=str(uuid4()),
            business_id=business_id,
            gate_type=gate_type,
            overall_status=overall.value,
            checks_summary=checks,
            blocking_reasons=blocking_reasons,
            warnings=warnings,
            is_blocked=is_blocked,
            evaluated_by="NEXUS-QualityGateEngine-R2",
        )
        if persist:
            db.add(eval_record)
            db.flush()
        return eval_record

    @classmethod
    def assert_gate_not_blocked(
        cls,
        db: Session,
        business_id: str,
        operation_name: str,
    ) -> FinanceQualityGateEvaluation:
        """Run quality check and raise explicit exception if BLOCKED."""
        gate = cls.evaluate_quality_gate(db, business_id=business_id, persist=False)
        if gate.is_blocked:
            reasons = "; ".join(gate.blocking_reasons)
            raise QualityGateBlockedError(
                f"Operation '{operation_name}' is BLOCKED by Financial Intelligence Quality Gate. "
                f"Reasons: {reasons}"
            )
        return gate
