"""Chart of Accounts (COA) Service for NEXUS Finance Brain (Phase 4A).

Provides account hierarchy management, classification validation, cycle detection,
and jurisdiction/standard default chart seeders.
"""

from typing import Any, Dict, List, Optional
from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.models.finance.account import (
    Account,
    AccountSubtype,
    AccountType,
    NormalBalance,
)


class AccountValidationError(Exception):
    """Raised when an account creation or update violates accounting invariants."""
    pass


class ChartOfAccountsService:
    """
    Manages general ledger account hierarchy and Chart of Accounts integrity.
    """

    @staticmethod
    def get_default_normal_balance(account_type: str) -> str:
        """Return the GAAP/IFRS standard polarity for a given account classification."""
        if account_type in (AccountType.ASSET.value, AccountType.EXPENSE.value):
            return NormalBalance.DEBIT.value
        elif account_type in (AccountType.LIABILITY.value, AccountType.EQUITY.value, AccountType.REVENUE.value):
            return NormalBalance.CREDIT.value
        raise AccountValidationError(f"Invalid account type: '{account_type}'")

    @classmethod
    def create_account(
        cls,
        db: Session,
        business_id: str,
        account_code: str,
        account_name: str,
        account_type: str,
        account_subtype: Optional[str] = None,
        normal_balance: Optional[str] = None,
        parent_account_id: Optional[str] = None,
        description: Optional[str] = None,
        is_active: bool = True,
        is_system: bool = False,
        is_monetary: bool = True,
        currency: str = "AED",
    ) -> Account:
        """
        Create a new general ledger account with validation.
        """
        # Validate business_id and code
        if not business_id or not business_id.strip():
            raise AccountValidationError("business_id is required.")
        if not account_code or not account_code.strip():
            raise AccountValidationError("account_code is required.")
        if not account_name or not account_name.strip():
            raise AccountValidationError("account_name is required.")

        account_code = account_code.strip()
        account_name = account_name.strip()

        # Validate account_type
        valid_types = {t.value for t in AccountType}
        if account_type not in valid_types:
            raise AccountValidationError(f"Invalid account_type '{account_type}'. Must be one of {valid_types}.")

        # Check unique code within business
        existing = db.execute(
            select(Account).where(
                and_(
                    Account.business_id == business_id,
                    Account.account_code == account_code,
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise AccountValidationError(
                f"Account with code '{account_code}' already exists for business '{business_id}'."
            )

        # Set default normal balance if not explicitly specified
        if not normal_balance:
            normal_balance = cls.get_default_normal_balance(account_type)
        else:
            valid_balances = {b.value for b in NormalBalance}
            if normal_balance not in valid_balances:
                raise AccountValidationError(f"Invalid normal_balance '{normal_balance}'. Must be DEBIT or CREDIT.")

        # Default subtype
        if not account_subtype:
            account_subtype = (
                AccountSubtype.OTHER_ASSETS.value if account_type == AccountType.ASSET.value
                else AccountSubtype.OTHER_LIABILITIES.value if account_type == AccountType.LIABILITY.value
                else AccountSubtype.OWNER_CAPITAL.value if account_type == AccountType.EQUITY.value
                else AccountSubtype.OPERATING_REVENUE.value if account_type == AccountType.REVENUE.value
                else AccountSubtype.OPERATING_EXPENSE.value
            )

        # Validate parent relationship
        parent = None
        if parent_account_id:
            parent = db.execute(
                select(Account).where(
                    and_(
                        Account.id == parent_account_id,
                        Account.business_id == business_id,
                    )
                )
            ).scalar_one_or_none()
            if not parent:
                raise AccountValidationError(f"Parent account '{parent_account_id}' does not exist in business '{business_id}'.")
            if parent.account_type != account_type:
                raise AccountValidationError(
                    f"Child account type '{account_type}' does not match parent account type '{parent.account_type}'."
                )

        account = Account(
            business_id=business_id,
            account_code=account_code,
            account_name=account_name,
            description=description,
            account_type=account_type,
            account_subtype=account_subtype,
            normal_balance=normal_balance,
            parent_account_id=parent_account_id,
            is_active=is_active,
            is_system=is_system,
            is_monetary=is_monetary,
            currency=currency,
        )
        db.add(account)
        db.flush()
        return account

    @classmethod
    def get_account_by_code(cls, db: Session, business_id: str, account_code: str) -> Optional[Account]:
        """Fetch an account by its unique code within a business."""
        return db.execute(
            select(Account).where(
                and_(
                    Account.business_id == business_id,
                    Account.account_code == account_code.strip(),
                )
            )
        ).scalar_one_or_none()

    @classmethod
    def get_account_by_id(cls, db: Session, business_id: str, account_id: str) -> Optional[Account]:
        """Fetch an account by primary key with business isolation check."""
        return db.execute(
            select(Account).where(
                and_(
                    Account.id == account_id,
                    Account.business_id == business_id,
                )
            )
        ).scalar_one_or_none()

    @classmethod
    def list_accounts(
        cls,
        db: Session,
        business_id: str,
        account_type: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> List[Account]:
        """List accounts for a business, optionally filtered by type or active state."""
        query = select(Account).where(Account.business_id == business_id)
        if account_type:
            query = query.where(Account.account_type == account_type)
        if is_active is not None:
            query = query.where(Account.is_active == is_active)
        query = query.order_by(Account.account_code)
        return list(db.execute(query).scalars().all())

    @classmethod
    def update_account(
        cls,
        db: Session,
        business_id: str,
        account_id: str,
        account_name: Optional[str] = None,
        description: Optional[str] = None,
        is_active: Optional[bool] = None,
        parent_account_id: Optional[str] = None,
    ) -> Account:
        """Update account attributes with validation against cyclic parent hierarchies."""
        account = cls.get_account_by_id(db, business_id, account_id)
        if not account:
            raise AccountValidationError(f"Account '{account_id}' not found in business '{business_id}'.")

        if account_name is not None:
            if not account_name.strip():
                raise AccountValidationError("Account name cannot be empty.")
            account.account_name = account_name.strip()

        if description is not None:
            account.description = description

        if is_active is not None:
            if not is_active and account.is_system:
                raise AccountValidationError(f"Cannot deactivate system-critical account '{account.account_code}'.")
            account.is_active = is_active

        if parent_account_id is not None:
            if parent_account_id == account.id:
                raise AccountValidationError("An account cannot be its own parent.")
            if parent_account_id != "":
                parent = cls.get_account_by_id(db, business_id, parent_account_id)
                if not parent:
                    raise AccountValidationError(f"Parent account '{parent_account_id}' not found.")
                if parent.account_type != account.account_type:
                    raise AccountValidationError("Child and parent account types must match.")
                # Cycle check
                curr = parent
                while curr.parent_account_id:
                    if curr.parent_account_id == account.id:
                        raise AccountValidationError(f"Cyclic hierarchy detected: '{account.account_code}' is an ancestor of '{parent.account_code}'.")
                    curr = cls.get_account_by_id(db, business_id, curr.parent_account_id)
                    if not curr:
                        break
                account.parent_account_id = parent_account_id
            else:
                account.parent_account_id = None

        db.flush()
        return account

    @classmethod
    def seed_default_chart_of_accounts(
        cls,
        db: Session,
        business_id: str,
        currency: str = "AED",
        template_name: str = "DEFAULT_SME",
    ) -> List[Account]:
        """
        Seed a comprehensive, professional default Chart of Accounts for an owner-operated business.
        Includes UAE Corporate Tax / VAT ready accounts, Suspense uncosted holds, and monetary flags.
        """
        # Blueprint: (code, name, type, subtype, normal_balance, is_monetary, is_system, parent_code)
        blueprint = [
            # 1000 - ASSETS
            ("1000", "Assets", AccountType.ASSET.value, AccountSubtype.OTHER_ASSETS.value, NormalBalance.DEBIT.value, False, True, None),
            ("1010", "Cash and Payment Gateway Clearing", AccountType.ASSET.value, AccountSubtype.CASH_AND_EQUIVALENTS.value, NormalBalance.DEBIT.value, True, True, "1000"),
            ("1020", "Operating Bank Account", AccountType.ASSET.value, AccountSubtype.CASH_AND_EQUIVALENTS.value, NormalBalance.DEBIT.value, True, False, "1000"),
            ("1030", "Petty Cash", AccountType.ASSET.value, AccountSubtype.CASH_AND_EQUIVALENTS.value, NormalBalance.DEBIT.value, True, False, "1000"),
            ("1100", "Trade Accounts Receivable (Debtors)", AccountType.ASSET.value, AccountSubtype.ACCOUNTS_RECEIVABLE.value, NormalBalance.DEBIT.value, True, True, "1000"),
            ("1210", "Merchandise Inventory Asset", AccountType.ASSET.value, AccountSubtype.INVENTORY.value, NormalBalance.DEBIT.value, False, True, "1000"),
            ("1310", "Vendor Prepayments / Advances", AccountType.ASSET.value, AccountSubtype.PREPAID_EXPENSES.value, NormalBalance.DEBIT.value, True, True, "1000"),
            ("1399", "Suspense - Uncosted Inventory Holds", AccountType.ASSET.value, AccountSubtype.SUSPENSE.value, NormalBalance.DEBIT.value, False, True, "1000"),
            ("1500", "Store Fixtures and Equipment", AccountType.ASSET.value, AccountSubtype.FIXED_ASSETS.value, NormalBalance.DEBIT.value, False, False, "1000"),
            ("1700", "Accumulated Depreciation - Equipment", AccountType.ASSET.value, AccountSubtype.ACCUMULATED_DEPRECIATION.value, NormalBalance.CREDIT.value, False, False, "1000"),
            
            # 2000 - LIABILITIES
            ("2000", "Liabilities", AccountType.LIABILITY.value, AccountSubtype.OTHER_LIABILITIES.value, NormalBalance.CREDIT.value, False, True, None),
            ("2010", "Trade Accounts Payable (Creditors)", AccountType.LIABILITY.value, AccountSubtype.ACCOUNTS_PAYABLE.value, NormalBalance.CREDIT.value, True, True, "2000"),
            ("2150", "Customer Advances / Deposits", AccountType.LIABILITY.value, AccountSubtype.OTHER_LIABILITIES.value, NormalBalance.CREDIT.value, True, True, "2000"),
            ("2210", "Sales Tax / VAT Output Payable", AccountType.LIABILITY.value, AccountSubtype.SALES_TAX_PAYABLE.value, NormalBalance.CREDIT.value, True, True, "2000"),
            ("2220", "Sales Tax / VAT Input Recoverable", AccountType.ASSET.value, AccountSubtype.OTHER_ASSETS.value, NormalBalance.DEBIT.value, True, True, "1000"),
            ("2500", "Bank Borrowings and Credit Facility", AccountType.LIABILITY.value, AccountSubtype.SHORT_TERM_DEBT.value, NormalBalance.CREDIT.value, True, False, "2000"),
            
            # 3000 - EQUITY
            ("3000", "Equity", AccountType.EQUITY.value, AccountSubtype.OWNER_CAPITAL.value, NormalBalance.CREDIT.value, False, True, None),
            ("3010", "Owner Capital / Contributed Capital", AccountType.EQUITY.value, AccountSubtype.OWNER_CAPITAL.value, NormalBalance.CREDIT.value, False, True, "3000"),
            ("3200", "Retained Earnings (Historical)", AccountType.EQUITY.value, AccountSubtype.RETAINED_EARNINGS.value, NormalBalance.CREDIT.value, False, True, "3000"),
            ("3300", "Owner Drawings / Distributions", AccountType.EQUITY.value, AccountSubtype.DIVIDENDS_PAID.value, NormalBalance.DEBIT.value, False, False, "3000"),
            
            # 4000 - REVENUE
            ("4000", "Operating Revenue", AccountType.REVENUE.value, AccountSubtype.OPERATING_REVENUE.value, NormalBalance.CREDIT.value, False, True, None),
            ("4010", "Gross Merchandise Sales", AccountType.REVENUE.value, AccountSubtype.OPERATING_REVENUE.value, NormalBalance.CREDIT.value, False, True, "4000"),
            ("4110", "Customer Promotional Discounts Allowed", AccountType.REVENUE.value, AccountSubtype.SALES_DISCOUNTS.value, NormalBalance.DEBIT.value, False, True, "4000"),
            ("4120", "Sales Returns and Allowances", AccountType.REVENUE.value, AccountSubtype.SALES_RETURNS.value, NormalBalance.DEBIT.value, False, True, "4000"),
            ("4200", "Other Operating Income", AccountType.REVENUE.value, AccountSubtype.OTHER_INCOME.value, NormalBalance.CREDIT.value, False, False, "4000"),
            
            # 5000 - COST OF GOODS SOLD
            ("5000", "Cost of Goods Sold", AccountType.EXPENSE.value, AccountSubtype.COST_OF_GOODS_SOLD.value, NormalBalance.DEBIT.value, False, True, None),
            ("5010", "Cost of Goods Sold - Finished Merchandise", AccountType.EXPENSE.value, AccountSubtype.COST_OF_GOODS_SOLD.value, NormalBalance.DEBIT.value, False, True, "5000"),
            
            # 6000 - OPERATING EXPENSES
            ("6000", "Operating Expenses", AccountType.EXPENSE.value, AccountSubtype.OPERATING_EXPENSE.value, NormalBalance.DEBIT.value, False, True, None),
            ("6010", "Rent and Occupancy Cost", AccountType.EXPENSE.value, AccountSubtype.OPERATING_EXPENSE.value, NormalBalance.DEBIT.value, False, False, "6000"),
            ("6020", "Utilities and Facilities", AccountType.EXPENSE.value, AccountSubtype.OPERATING_EXPENSE.value, NormalBalance.DEBIT.value, False, False, "6000"),
            ("6030", "Salaries and Staff Payroll", AccountType.EXPENSE.value, AccountSubtype.PAYROLL_EXPENSE.value, NormalBalance.DEBIT.value, False, False, "6000"),
            ("6040", "Advertising and Marketing", AccountType.EXPENSE.value, AccountSubtype.OPERATING_EXPENSE.value, NormalBalance.DEBIT.value, False, False, "6000"),
            ("6050", "Logistics, Delivery and Inbound Freight", AccountType.EXPENSE.value, AccountSubtype.OPERATING_EXPENSE.value, NormalBalance.DEBIT.value, False, False, "6000"),
            ("6060", "General Supplies and Administration", AccountType.EXPENSE.value, AccountSubtype.OPERATING_EXPENSE.value, NormalBalance.DEBIT.value, False, False, "6000"),
            ("6700", "Depreciation and Amortization Expense", AccountType.EXPENSE.value, AccountSubtype.DEPRECIATION_EXPENSE.value, NormalBalance.DEBIT.value, False, False, "6000"),
            
            # 8000 - NON-OPERATING INCOME & FINANCIAL GAINS
            ("8000", "Other Income and Financial Gains", AccountType.REVENUE.value, AccountSubtype.OTHER_INCOME.value, NormalBalance.CREDIT.value, False, True, None),
            ("8100", "Unrealized Foreign Exchange Gain / Loss", AccountType.REVENUE.value, AccountSubtype.OTHER_INCOME.value, NormalBalance.CREDIT.value, True, True, "8000"),
            ("8110", "Realized Foreign Exchange Gain / Loss", AccountType.REVENUE.value, AccountSubtype.OTHER_INCOME.value, NormalBalance.CREDIT.value, True, True, "8000"),
            
            # 8500 - NON-OPERATING EXPENSES & TAXES
            ("8500", "Non-Operating Expenses and Taxes", AccountType.EXPENSE.value, AccountSubtype.FINANCE_EXPENSE.value, NormalBalance.DEBIT.value, False, True, None),
            ("8200", "Corporate Income Tax Expense", AccountType.EXPENSE.value, AccountSubtype.TAX_EXPENSE.value, NormalBalance.DEBIT.value, False, True, "8500"),
        ]

        created_accounts: Dict[str, Account] = {}

        # First pass: create parent accounts (those without parent_code)
        for item in blueprint:
            code, name, atype, subtype, norm, is_mon, is_sys, parent_code = item
            if parent_code is None:
                existing = cls.get_account_by_code(db, business_id, code)
                if not existing:
                    acc = cls.create_account(
                        db=db,
                        business_id=business_id,
                        account_code=code,
                        account_name=name,
                        account_type=atype,
                        account_subtype=subtype,
                        normal_balance=norm,
                        parent_account_id=None,
                        is_active=True,
                        is_system=is_sys,
                        is_monetary=is_mon,
                        currency=currency,
                    )
                    created_accounts[code] = acc
                else:
                    created_accounts[code] = existing

        # Second pass: create child accounts linking to parents
        for item in blueprint:
            code, name, atype, subtype, norm, is_mon, is_sys, parent_code = item
            if parent_code is not None:
                existing = cls.get_account_by_code(db, business_id, code)
                if not existing:
                    parent = created_accounts.get(parent_code) or cls.get_account_by_code(db, business_id, parent_code)
                    parent_id = parent.id if parent else None
                    acc = cls.create_account(
                        db=db,
                        business_id=business_id,
                        account_code=code,
                        account_name=name,
                        account_type=atype,
                        account_subtype=subtype,
                        normal_balance=norm,
                        parent_account_id=parent_id,
                        is_active=True,
                        is_system=is_sys,
                        is_monetary=is_mon,
                        currency=currency,
                    )
                    created_accounts[code] = acc
                else:
                    created_accounts[code] = existing

        db.flush()
        return list(created_accounts.values())

    @classmethod
    def ensure_control_accounts(
        cls,
        db: Session,
        business_id: str,
        currency: str = "AED",
    ) -> dict[str, Any]:
        """Idempotently ensure WP-16/WP-18 control accounts (1310, 2150) exist with valid types."""
        control_specs = [
            (
                "1310",
                "Vendor Prepayments / Advances",
                AccountType.ASSET.value,
                AccountSubtype.PREPAID_EXPENSES.value,
                NormalBalance.DEBIT.value,
                "1000",
            ),
            (
                "2150",
                "Customer Advances / Deposits",
                AccountType.LIABILITY.value,
                AccountSubtype.OTHER_LIABILITIES.value,
                NormalBalance.CREDIT.value,
                "2000",
            ),
        ]
        created_codes: list[str] = []
        existing_codes: list[str] = []
        accounts_out: list[dict[str, Any]] = []

        for code, name, atype, subtype, norm, parent_code in control_specs:
            acc = cls.get_account_by_code(db, business_id, code)
            if acc is not None:
                if acc.account_type != atype:
                    raise AccountValidationError(
                        f"Control account {code} has unexpected type '{acc.account_type}'; expected '{atype}'."
                    )
                existing_codes.append(code)
            else:
                parent = cls.get_account_by_code(db, business_id, parent_code)
                acc = cls.create_account(
                    db=db,
                    business_id=business_id,
                    account_code=code,
                    account_name=name,
                    account_type=atype,
                    account_subtype=subtype,
                    normal_balance=norm,
                    parent_account_id=parent.id if parent else None,
                    is_active=True,
                    is_system=True,
                    is_monetary=True,
                    currency=currency,
                )
                created_codes.append(code)
            accounts_out.append(
                {
                    "id": acc.id,
                    "account_code": acc.account_code,
                    "account_name": acc.account_name,
                    "account_type": acc.account_type,
                    "account_subtype": acc.account_subtype,
                    "normal_balance": acc.normal_balance,
                    "currency": acc.currency,
                    "is_system": acc.is_system,
                    "is_active": acc.is_active,
                }
            )

        db.flush()
        return {
            "business_id": business_id,
            "currency": currency,
            "created_codes": created_codes,
            "existing_codes": existing_codes,
            "accounts": accounts_out,
        }
