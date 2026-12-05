"""Core Financial Statements Service for NEXUS Finance Brain (Phase 4B).

Generates formal Profit and Loss (Income Statement), Balance Sheet,
Cash Flow Statement (Direct Cash Movement Analysis), General Ledger Account Cards,
and Subledger Summaries directly from posted General Ledger balances.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from app.models.finance.account import Account, AccountType, NormalBalance
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
)
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.trial_balance_service import TrialBalanceService


class FinancialStatementService:
    """
    Produces authoritative financial statements reconciled directly to General Ledger postings.
    """

    CASH_ACCOUNT_CODES = {"1010", "1020", "1030"}

    @classmethod
    def generate_income_statement(
        cls,
        db: Session,
        business_id: str,
        start_date: date,
        end_date: date,
        comparative_start_date: Optional[date] = None,
        comparative_end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Compile Income Statement (P&L) for the period between start_date and end_date:
        Operating Revenue - COGS = Gross Profit
        Gross Profit - Operating Expenses = Operating Income (EBITDA)
        EBITDA - Depreciation = EBIT
        EBIT + Non-Operating Income - Taxes = Net Income
        """
        primary = cls._calculate_pnl_metrics(db, business_id, start_date, end_date)
        comparative = None
        if comparative_start_date and comparative_end_date:
            comparative = cls._calculate_pnl_metrics(db, business_id, comparative_start_date, comparative_end_date)

        return {
            "business_id": business_id,
            "report_name": "Profit and Loss Statement (Income Statement)",
            "currency": "AED",
            "period": {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
            "primary": primary,
            "comparative": comparative,
        }

    @classmethod
    def _calculate_pnl_metrics(cls, db: Session, business_id: str, start_date: date, end_date: date) -> Dict[str, Any]:
        valid_statuses = [JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]

        # Aggregate Revenue and Expense lines posted within the period
        lines = db.execute(
            select(
                Account.account_code,
                Account.account_name,
                Account.account_type,
                Account.account_subtype,
                Account.normal_balance,
                func.coalesce(func.sum(JournalLine.debit_amount), Decimal("0.0000")).label("total_dr"),
                func.coalesce(func.sum(JournalLine.credit_amount), Decimal("0.0000")).label("total_cr"),
            )
            .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .join(Account, JournalLine.account_id == Account.id)
            .where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_(valid_statuses),
                    JournalEntry.accounting_date >= start_date,
                    JournalEntry.accounting_date <= end_date,
                    Account.account_type.in_([AccountType.REVENUE.value, AccountType.EXPENSE.value]),
                )
            )
            .group_by(Account.id, Account.account_code, Account.account_name, Account.account_type, Account.account_subtype, Account.normal_balance)
        ).all()

        gross_sales = Decimal("0.0000")
        discounts = Decimal("0.0000")
        returns = Decimal("0.0000")
        other_revenue = Decimal("0.0000")

        cogs = Decimal("0.0000")
        depreciation = Decimal("0.0000")
        tax_expense = Decimal("0.0000")
        opex_breakdown: Dict[str, Decimal] = {}

        for row in lines:
            code = row.account_code
            dr = row.total_dr
            cr = row.total_cr

            if row.account_type == AccountType.REVENUE.value:
                net_cr = cr - dr
                if code == "4010":
                    gross_sales += net_cr
                elif code == "4110":
                    # Discounts normal balance is Debit
                    discounts += (dr - cr)
                elif code == "4120":
                    returns += (dr - cr)
                else:
                    other_revenue += net_cr
            elif row.account_type == AccountType.EXPENSE.value:
                net_dr = dr - cr
                if code == "5010":
                    cogs += net_dr
                elif code == "6700":
                    depreciation += net_dr
                elif code == "8200":
                    tax_expense += net_dr
                else:
                    cat_name = row.account_name
                    opex_breakdown[cat_name] = opex_breakdown.get(cat_name, Decimal("0.0000")) + net_dr

        net_sales = gross_sales - discounts - returns
        gross_profit = net_sales - cogs
        total_opex = sum(opex_breakdown.values(), Decimal("0.0000"))
        ebitda = gross_profit - total_opex
        ebit = ebitda - depreciation
        net_profit = ebit + other_revenue - tax_expense

        # Check for uncosted inventory holds in Account 1399
        suspense_acc = ChartOfAccountsService.get_account_by_code(db, business_id, "1399")
        suspense_hold_balance = Decimal("0.0000")
        if suspense_acc:
            suspense_hold = db.execute(
                select(func.coalesce(func.sum(JournalLine.debit_amount - JournalLine.credit_amount), Decimal("0.0000")))
                .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
                .where(
                    and_(
                        JournalEntry.business_id == business_id,
                        JournalEntry.status.in_(valid_statuses),
                        JournalLine.account_id == suspense_acc.id,
                        JournalEntry.accounting_date <= end_date,
                    )
                )
            ).scalar() or Decimal("0.0000")
            suspense_hold_balance = suspense_hold

        return {
            "gross_sales": str(gross_sales),
            "discounts_allowed": str(discounts),
            "returns_and_allowances": str(returns),
            "net_revenue": str(net_sales),
            "cogs": str(cogs),
            "gross_profit": str(gross_profit),
            "uncosted_inventory_hold_balance": str(suspense_hold_balance),
            "cost_disclosure": "Complete" if suspense_hold_balance == Decimal("0.0000") else f"Note: AED {suspense_hold_balance} in uncosted sales inventory holds (Migration 027)",
            "operating_expenses": {k: str(v) for k, v in sorted(opex_breakdown.items())},
            "total_operating_expenses": str(total_opex),
            "ebitda": str(ebitda),
            "depreciation": str(depreciation),
            "operating_income_ebit": str(ebit),
            "other_income": str(other_revenue),
            "tax_expense": str(tax_expense),
            "net_income": str(net_profit),
        }

    @classmethod
    def generate_balance_sheet(
        cls,
        db: Session,
        business_id: str,
        as_of_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Compile Balance Sheet as of a specified date:
        Assets = Current Assets + Non-Current Assets
        Liabilities = Current Liabilities + Non-Current Liabilities
        Equity = Owner Capital + Retained Earnings + Current Period Net Income
        Validates the fundamental accounting identity: Assets = Liabilities + Equity.
        """
        ref_date = as_of_date or date.today()
        tb = TrialBalanceService.generate_trial_balance(db, business_id, as_of_date=ref_date)

        current_assets: Dict[str, Decimal] = {}
        fixed_assets: Dict[str, Decimal] = {}
        accum_dep: Decimal = Decimal("0.0000")

        current_liabilities: Dict[str, Decimal] = {}
        long_term_liabilities: Dict[str, Decimal] = {}

        capital_accounts: Dict[str, Decimal] = {}
        retained_earnings: Decimal = Decimal("0.0000")

        total_revenue_inception = Decimal("0.0000")
        total_expense_inception = Decimal("0.0000")

        for line in tb.line_items:
            # Signed balances relative to polarity ensure balanced Trial Balance always produces a balanced Balance Sheet
            net_dr = line.net_debit - line.net_credit
            net_cr = line.net_credit - line.net_debit

            if line.account_type == AccountType.ASSET.value:
                if line.account_code in cls.CASH_ACCOUNT_CODES:
                    current_assets["Cash and Cash Equivalents"] = current_assets.get("Cash and Cash Equivalents", Decimal("0.0000")) + net_dr
                elif line.account_code == "1100":
                    current_assets["Trade Accounts Receivable"] = net_dr
                elif line.account_code == "1210":
                    current_assets["Merchandise Inventory Asset"] = net_dr
                elif line.account_code == "1399":
                    current_assets["Suspense - Uncosted Inventory Holds"] = net_dr
                elif line.account_code == "1500":
                    fixed_assets[line.account_name] = net_dr
                elif line.account_code == "1700":
                    accum_dep += net_cr
                else:
                    current_assets[line.account_name] = net_dr

            elif line.account_type == AccountType.LIABILITY.value:
                if line.account_code == "2010":
                    current_liabilities["Trade Accounts Payable"] = net_cr
                elif line.account_code == "2210":
                    current_liabilities["Sales Tax / VAT Output Payable"] = net_cr
                elif line.account_code == "2500":
                    long_term_liabilities[line.account_name] = net_cr
                else:
                    current_liabilities[line.account_name] = net_cr

            elif line.account_type == AccountType.EQUITY.value:
                if line.account_code == "3200":
                    retained_earnings += net_cr
                elif line.account_code == "3300":
                    # Drawings is contra-equity (Debit reduces equity, Credit increases)
                    capital_accounts["Owner Drawings"] = -net_dr
                else:
                    capital_accounts[line.account_name] = net_cr

            elif line.account_type == AccountType.REVENUE.value:
                total_revenue_inception += net_cr
            elif line.account_type == AccountType.EXPENSE.value:
                total_expense_inception += net_dr

        # Calculate Inception-to-Date Net Income (Earnings)
        current_period_earnings = (total_revenue_inception - total_expense_inception).quantize(Decimal("0.0001"))

        tot_cur_assets = sum(current_assets.values(), Decimal("0.0000"))
        tot_fa_gross = sum(fixed_assets.values(), Decimal("0.0000"))
        tot_fa_net = tot_fa_gross - accum_dep
        total_assets = tot_cur_assets + tot_fa_net

        tot_cur_liab = sum(current_liabilities.values(), Decimal("0.0000"))
        tot_lt_liab = sum(long_term_liabilities.values(), Decimal("0.0000"))
        total_liabilities = tot_cur_liab + tot_lt_liab

        tot_capital = sum(capital_accounts.values(), Decimal("0.0000"))
        total_equity = tot_capital + retained_earnings + current_period_earnings

        total_liab_equity = total_liabilities + total_equity
        balance_discrepancy = (total_assets - total_liab_equity).quantize(Decimal("0.0001"))
        is_balanced = (abs(balance_discrepancy) < Decimal("0.0010"))

        return {
            "business_id": business_id,
            "report_name": "Balance Sheet (Statement of Financial Position)",
            "as_of_date": ref_date.isoformat(),
            "currency": "AED",
            "is_balanced": is_balanced,
            "balance_discrepancy": str(balance_discrepancy),
            "assets": {
                "current_assets": {k: str(v) for k, v in current_assets.items()},
                "total_current_assets": str(tot_cur_assets),
                "non_current_assets": {
                    "gross_fixed_assets": str(tot_fa_gross),
                    "accumulated_depreciation": str(accum_dep),
                    "net_fixed_assets": str(tot_fa_net),
                },
                "total_assets": str(total_assets),
            },
            "liabilities": {
                "current_liabilities": {k: str(v) for k, v in current_liabilities.items()},
                "total_current_liabilities": str(tot_cur_liab),
                "non_current_liabilities": {k: str(v) for k, v in long_term_liabilities.items()},
                "total_liabilities": str(total_liabilities),
            },
            "equity": {
                "contributed_capital": {k: str(v) for k, v in capital_accounts.items()},
                "retained_earnings_historical": str(retained_earnings),
                "current_period_earnings": str(current_period_earnings),
                "total_equity": str(total_equity),
            },
            "total_liabilities_and_equity": str(total_liab_equity),
        }

    @classmethod
    def generate_cash_flow_statement(
        cls,
        db: Session,
        business_id: str,
        start_date: date,
        end_date: date,
        comparative_start_date: Optional[date] = None,
        comparative_end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Compile Cash Flow Statement using direct cash journal movement analysis:
        Examines all POSTED journal lines touching cash accounts (1010, 1020, 1030)
        and classifies contra-accounts into Operating, Investing, and Financing activities.
        Guarantees that Ending Cash exactly equals Balance Sheet Cash at end_date.
        """
        primary = cls._calculate_cash_flow_metrics(db, business_id, start_date, end_date)
        comparative = None
        if comparative_start_date and comparative_end_date:
            comparative = cls._calculate_cash_flow_metrics(db, business_id, comparative_start_date, comparative_end_date)

        return {
            "business_id": business_id,
            "report_name": "Statement of Cash Flows (Direct Cash Movement Analysis)",
            "currency": "AED",
            "period": {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
            "primary": primary,
            "comparative": comparative,
            **primary,
        }

    @classmethod
    def _calculate_cash_flow_metrics(
        cls,
        db: Session,
        business_id: str,
        start_date: date,
        end_date: date,
    ) -> Dict[str, Any]:
        valid_statuses = [JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]

        # 1. Opening Cash Balance (prior to start_date)
        cash_accounts = db.execute(
            select(Account).where(
                and_(
                    Account.business_id == business_id,
                    Account.account_code.in_(list(cls.CASH_ACCOUNT_CODES)),
                )
            )
        ).scalars().all()
        cash_account_ids = {a.id for a in cash_accounts}

        opening_cash = Decimal("0.0000")
        if cash_account_ids:
            prior_net = db.execute(
                select(func.coalesce(func.sum(JournalLine.debit_amount - JournalLine.credit_amount), Decimal("0.0000")))
                .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
                .where(
                    and_(
                        JournalEntry.business_id == business_id,
                        JournalEntry.status.in_(valid_statuses),
                        JournalLine.account_id.in_(list(cash_account_ids)),
                        JournalEntry.accounting_date < start_date,
                    )
                )
            ).scalar() or Decimal("0.0000")
            opening_cash = prior_net

        # 2. Analyze Cash entries during the period
        cash_entries = db.execute(
            select(JournalEntry)
            .join(JournalLine, JournalEntry.id == JournalLine.journal_entry_id)
            .where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_(valid_statuses),
                    JournalEntry.accounting_date >= start_date,
                    JournalEntry.accounting_date <= end_date,
                    JournalLine.account_id.in_(list(cash_account_ids)),
                )
            )
            .distinct()
        ).scalars().all()

        operating_inflows = Decimal("0.0000")
        operating_outflows = Decimal("0.0000")
        investing_cash_flow = Decimal("0.0000")
        financing_cash_flow = Decimal("0.0000")

        for entry in cash_entries:
            # Net cash impact of this entry
            net_entry_cash = Decimal("0.0000")
            for line in entry.lines:
                if line.account_id in cash_account_ids:
                    net_entry_cash += (line.debit_amount - line.credit_amount)

            # Classify by inspecting contra-lines
            has_investing = any(l.account.account_type == AccountType.ASSET.value and l.account.account_code in ("1500", "1700") for l in entry.lines if l.account_id not in cash_account_ids)
            has_financing = any(l.account.account_type == AccountType.EQUITY.value or l.account.account_code in ("2500", "3010", "3300") for l in entry.lines if l.account_id not in cash_account_ids)

            if has_investing:
                investing_cash_flow += net_entry_cash
            elif has_financing:
                financing_cash_flow += net_entry_cash
            else:
                # Default is operating activity (sales receipts, supplier disbursements, opex)
                if net_entry_cash >= Decimal("0.0000"):
                    operating_inflows += net_entry_cash
                else:
                    operating_outflows += abs(net_entry_cash)

        net_operating = operating_inflows - operating_outflows
        net_change_in_cash = net_operating + investing_cash_flow + financing_cash_flow
        ending_cash = opening_cash + net_change_in_cash

        return {
            "cash_flows_from_operating_activities": {
                "cash_receipts_from_operations": str(operating_inflows),
                "cash_paid_for_operations_and_suppliers": str(operating_outflows),
                "net_cash_from_operating_activities": str(net_operating),
            },
            "cash_flows_from_investing_activities": {
                "capital_expenditures_and_asset_transactions": str(investing_cash_flow),
                "net_cash_from_investing_activities": str(investing_cash_flow),
            },
            "cash_flows_from_financing_activities": {
                "owner_capital_drawings_and_borrowings": str(financing_cash_flow),
                "net_cash_from_financing_activities": str(financing_cash_flow),
            },
            "reconciliation": {
                "net_change_in_cash": str(net_change_in_cash),
                "opening_cash_balance": str(opening_cash),
                "ending_cash_balance": str(ending_cash),
            },
        }

    @classmethod
    def get_account_ledger_activity(
        cls,
        db: Session,
        business_id: str,
        account_code: str,
        start_date: date,
        end_date: date,
    ) -> Dict[str, Any]:
        """
        Compile detailed general ledger account card / transaction activity ledger.
        """
        account = ChartOfAccountsService.get_account_by_code(db, business_id, account_code)
        if not account:
            raise ValueError(f"Account with code '{account_code}' does not exist.")

        valid_statuses = [JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]

        # Opening balance prior to start_date
        prior_dr = db.execute(
            select(func.coalesce(func.sum(JournalLine.debit_amount), Decimal("0.0000")))
            .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_(valid_statuses),
                    JournalLine.account_id == account.id,
                    JournalEntry.accounting_date < start_date,
                )
            )
        ).scalar() or Decimal("0.0000")

        prior_cr = db.execute(
            select(func.coalesce(func.sum(JournalLine.credit_amount), Decimal("0.0000")))
            .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_(valid_statuses),
                    JournalLine.account_id == account.id,
                    JournalEntry.accounting_date < start_date,
                )
            )
        ).scalar() or Decimal("0.0000")

        opening_balance = (prior_dr - prior_cr) if account.normal_balance == NormalBalance.DEBIT.value else (prior_cr - prior_dr)

        # Transactions during the period
        lines = db.execute(
            select(JournalLine, JournalEntry)
            .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_(valid_statuses),
                    JournalLine.account_id == account.id,
                    JournalEntry.accounting_date >= start_date,
                    JournalEntry.accounting_date <= end_date,
                )
            )
            .order_by(JournalEntry.accounting_date, JournalEntry.created_at, JournalLine.line_number)
        ).all()

        running = opening_balance
        activity = []
        period_debits = Decimal("0.0000")
        period_credits = Decimal("0.0000")

        for line, entry in lines:
            period_debits += line.debit_amount
            period_credits += line.credit_amount

            if account.normal_balance == NormalBalance.DEBIT.value:
                running += (line.debit_amount - line.credit_amount)
            else:
                running += (line.credit_amount - line.debit_amount)

            activity.append({
                "entry_id": entry.id,
                "entry_number": entry.entry_number,
                "accounting_date": entry.accounting_date.isoformat(),
                "description": line.description or entry.description,
                "debit": str(line.debit_amount),
                "credit": str(line.credit_amount),
                "running_balance": str(running),
            })

        return {
            "business_id": business_id,
            "account_code": account.account_code,
            "account_name": account.account_name,
            "account_type": account.account_type,
            "normal_balance": account.normal_balance,
            "period": {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
            "opening_balance": str(opening_balance),
            "period_debits": str(period_debits),
            "period_credits": str(period_credits),
            "closing_balance": str(running),
            "transaction_count": len(activity),
            "transactions": activity,
        }
