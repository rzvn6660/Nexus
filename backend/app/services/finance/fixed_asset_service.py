"""Fixed Assets and Depreciation Service for NEXUS Finance Brain (Phase 4B).

Manages Fixed Asset capitalization, deterministic Straight-Line depreciation schedules,
monthly journal posting, disposal/impairment workflows, and Asset-to-GL reconciliation.
"""

import calendar
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from dateutil.relativedelta import relativedelta
from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from app.models.finance.account import Account
from app.models.finance.fixed_asset import (
    AssetCategory,
    AssetStatus,
    DepreciationMethod,
    DepreciationSchedule,
    FixedAsset,
)
from app.models.finance.journal import JournalSourceType
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService, LedgerError


class FixedAssetError(Exception):
    """Base exception for fixed asset operations."""
    pass


class FixedAssetService:
    """
    Core service for managing capital assets, depreciation runs, disposals, and asset ledger integrity.
    """

    ACCOUNT_FIXED_ASSETS = "1500"      # Store Fixtures and Equipment
    ACCOUNT_ACCUM_DEP = "1700"         # Accumulated Depreciation - Equipment
    ACCOUNT_DEP_EXPENSE = "6700"       # Depreciation and Amortization Expense
    ACCOUNT_BANK = "1020"              # Operating Bank Account
    ACCOUNT_DISPOSAL_GAIN = "4200"     # Other Operating Income (Gain on Disposal)
    ACCOUNT_DISPOSAL_LOSS = "6060"     # General Supplies & Admin (Loss on Disposal)

    @classmethod
    def generate_next_asset_tag(cls, db: Session, business_id: str, year: int) -> str:
        """Generate monotonic asset tag e.g. FA-2026-00001."""
        prefix = f"FA-{year:04d}-"
        count = db.execute(
            select(func.count(FixedAsset.id)).where(
                and_(
                    FixedAsset.business_id == business_id,
                    FixedAsset.asset_tag.like(f"{prefix}%"),
                )
            )
        ).scalar() or 0
        return f"{prefix}{count + 1:05d}"

    @classmethod
    def create_asset(
        cls,
        db: Session,
        business_id: str,
        name: str,
        acquisition_date: date,
        acquisition_cost: Decimal,
        useful_life_months: int,
        category: str = AssetCategory.STORE_FIXTURES.value,
        salvage_value: Decimal = Decimal("0.0000"),
        asset_tag: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> FixedAsset:
        """Register a capital asset in DRAFT status."""
        if not name or not name.strip():
            raise FixedAssetError("Asset name is required.")
        cost = Decimal(str(acquisition_cost)).quantize(Decimal("0.0001"))
        salvage = Decimal(str(salvage_value)).quantize(Decimal("0.0001"))
        if cost <= Decimal("0.0000"):
            raise FixedAssetError("Acquisition cost must be strictly positive.")
        if salvage < Decimal("0.0000") or salvage >= cost:
            raise FixedAssetError("Salvage value cannot be negative or equal/exceed acquisition cost.")
        if useful_life_months <= 0:
            raise FixedAssetError("Useful life must be at least 1 month.")

        if not asset_tag:
            asset_tag = cls.generate_next_asset_tag(db, business_id, acquisition_date.year)

        # Accounts
        fa_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_FIXED_ASSETS)
        accum_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_ACCUM_DEP)
        dep_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_DEP_EXPENSE)

        if not (fa_acc and accum_acc and dep_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency="AED")
            fa_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_FIXED_ASSETS)
            accum_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_ACCUM_DEP)
            dep_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_DEP_EXPENSE)

        asset = FixedAsset(
            business_id=business_id,
            asset_tag=asset_tag,
            name=name.strip(),
            category=category,
            acquisition_date=acquisition_date,
            acquisition_cost=cost,
            salvage_value=salvage,
            useful_life_months=useful_life_months,
            depreciation_method=DepreciationMethod.STRAIGHT_LINE.value,
            asset_account_id=fa_acc.id,
            accum_dep_account_id=accum_acc.id,
            dep_expense_account_id=dep_acc.id,
            accumulated_depreciation=Decimal("0.0000"),
            net_book_value=cost,
            status=AssetStatus.DRAFT.value,
            notes=notes,
        )
        db.add(asset)
        db.flush()
        return asset

    @classmethod
    def capitalize_asset(
        cls,
        db: Session,
        business_id: str,
        asset_id: str,
        capitalized_by: Optional[str] = None,
        payment_source_account: str = "1020",
        actor_role: Optional[str] = None,
    ) -> FixedAsset:
        """
        Capitalize asset, post initial acquisition journal to General Ledger:
        Dr Fixed Assets (1500)
        Cr Operating Bank (1020) or Accounts Payable (2010)
        And deterministically generate monthly straight-line depreciation schedule.
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=capitalized_by,
            actor_role=actor_role,
            default_system_actor="system_asset_service",
            error_cls=FixedAssetError,
        )
        asset = db.get(FixedAsset, asset_id)
        if not asset or asset.business_id != business_id:
            raise FixedAssetError(f"Asset '{asset_id}' not found.")
        if asset.status != AssetStatus.DRAFT.value:
            raise FixedAssetError(f"Asset is in status '{asset.status}', cannot be capitalized.")

        bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, payment_source_account)
        if not bank_acc:
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency="AED")
            bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, payment_source_account)

        # 1. Post acquisition journal to GL
        gl_lines = [
            {
                "account_id": asset.asset_account_id,
                "debit_amount": asset.acquisition_cost,
                "credit_amount": Decimal("0.0000"),
                "description": f"Capitalization of {asset.asset_tag} - {asset.name}",
            },
            {
                "account_id": bank_acc.id,
                "debit_amount": Decimal("0.0000"),
                "credit_amount": asset.acquisition_cost,
                "description": f"Settlement for Capital Asset {asset.asset_tag}",
            },
        ]

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=asset.acquisition_date,
            accounting_date=asset.acquisition_date,
            description=f"Fixed Asset Acquisition: {asset.asset_tag} ({asset.name})",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"fixed_asset_{asset.id}",
            currency="AED",
            created_by=resolved_actor,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Capitalized fixed asset {asset.asset_tag}",
            actor_role=resolved_role,
            is_system_origin=True,
        )

        asset.status = AssetStatus.CAPITALIZED.value
        asset.capitalized_at = datetime.now(timezone.utc)
        asset.capitalized_by = resolved_actor
        asset.acquisition_journal_entry_id = posted_journal.id

        # 2. Generate deterministic monthly depreciation schedule
        depreciable_base = asset.acquisition_cost - asset.salvage_value
        monthly_dep = (depreciable_base / Decimal(str(asset.useful_life_months))).quantize(Decimal("0.0001"))

        schedules = []
        accum = Decimal("0.0000")
        current_date = asset.acquisition_date

        for m in range(1, asset.useful_life_months + 1):
            start_month = current_date + relativedelta(months=m - 1)
            _, last_day = calendar.monthrange(start_month.year, start_month.month)
            schedule_date = start_month.replace(day=last_day)
            # For final month, adjust for rounding variance to reach exact salvage value
            if m == asset.useful_life_months:
                dep_amount = depreciable_base - accum
            else:
                dep_amount = monthly_dep

            accum += dep_amount
            rem_book = asset.acquisition_cost - accum

            sched = DepreciationSchedule(
                business_id=business_id,
                asset_id=asset.id,
                period_number=m,
                schedule_date=schedule_date,
                depreciation_amount=dep_amount,
                accumulated_depreciation=accum,
                remaining_book_value=rem_book,
                is_posted=False,
            )
            db.add(sched)
            schedules.append(sched)

        asset.schedules = schedules
        db.flush()
        return asset

    @classmethod
    def post_depreciation_entry(
        cls,
        db: Session,
        business_id: str,
        asset_id: str,
        period_number: int,
        posted_by: Optional[str] = None,
        actor_role: Optional[str] = None,
    ) -> DepreciationSchedule:
        """
        Post a specific scheduled monthly depreciation entry to General Ledger:
        Dr Depreciation Expense (6700)
        Cr Accumulated Depreciation (1700)
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=posted_by,
            actor_role=actor_role,
            default_system_actor="system_depreciation_runner",
            error_cls=FixedAssetError,
        )
        sched = db.execute(
            select(DepreciationSchedule).where(
                and_(
                    DepreciationSchedule.business_id == business_id,
                    DepreciationSchedule.asset_id == asset_id,
                    DepreciationSchedule.period_number == period_number,
                )
            )
        ).scalar_one_or_none()
        if not sched:
            raise FixedAssetError(f"Depreciation schedule for asset '{asset_id}' period {period_number} not found.")
        if sched.is_posted:
            return sched

        asset = sched.asset
        if asset.status != AssetStatus.CAPITALIZED.value:
            raise FixedAssetError(f"Cannot post depreciation for asset in status '{asset.status}'.")

        gl_lines = [
            {
                "account_id": asset.dep_expense_account_id,
                "debit_amount": sched.depreciation_amount,
                "credit_amount": Decimal("0.0000"),
                "description": f"Depreciation Month {sched.period_number} for {asset.asset_tag}",
            },
            {
                "account_id": asset.accum_dep_account_id,
                "debit_amount": Decimal("0.0000"),
                "credit_amount": sched.depreciation_amount,
                "description": f"Accumulated Depreciation for {asset.asset_tag}",
            },
        ]

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=sched.schedule_date,
            accounting_date=sched.schedule_date,
            description=f"Monthly Depreciation: {asset.asset_tag} Period {sched.period_number}",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"dep_sched_{sched.id}",
            currency="AED",
            created_by=resolved_actor,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Depreciation run for {asset.asset_tag} period {sched.period_number}",
            actor_role=resolved_role,
            is_system_origin=True,
        )

        sched.is_posted = True
        sched.journal_entry_id = posted_journal.id

        # Update asset balances
        asset.accumulated_depreciation += sched.depreciation_amount
        asset.update_book_value()
        db.flush()
        return sched

    @classmethod
    def dispose_asset(
        cls,
        db: Session,
        business_id: str,
        asset_id: str,
        disposal_date: date,
        proceeds: Decimal = Decimal("0.0000"),
        disposed_by: Optional[str] = None,
        actor_role: Optional[str] = None,
    ) -> FixedAsset:
        """
        Dispose of fixed asset, recognize proceeds, remove historical cost and accum dep from GL,
        and recognize Gain / Loss on Disposal.
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=disposed_by,
            actor_role=actor_role,
            default_system_actor="system_asset_service",
            error_cls=FixedAssetError,
        )
        asset = db.get(FixedAsset, asset_id)
        if not asset or asset.business_id != business_id:
            raise FixedAssetError(f"Asset '{asset_id}' not found.")
        if asset.status != AssetStatus.CAPITALIZED.value:
            raise FixedAssetError(f"Asset in status '{asset.status}' cannot be disposed.")

        proc = Decimal(str(proceeds)).quantize(Decimal("0.0001"))
        net_book = asset.net_book_value
        gain_loss = (proc - net_book).quantize(Decimal("0.0001"))

        bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_BANK)
        gain_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_DISPOSAL_GAIN)
        loss_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_DISPOSAL_LOSS)

        if not (bank_acc and gain_acc and loss_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency="AED")
            bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_BANK)
            gain_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_DISPOSAL_GAIN)
            loss_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_DISPOSAL_LOSS)

        gl_lines = []
        # 1. Debit Cash/Bank for proceeds (if > 0)
        if proc > Decimal("0.0000"):
            gl_lines.append({
                "account_id": bank_acc.id,
                "debit_amount": proc,
                "credit_amount": Decimal("0.0000"),
                "description": f"Disposal Proceeds for {asset.asset_tag}",
            })

        # 2. Debit Accumulated Depreciation to clear contra-asset
        if asset.accumulated_depreciation > Decimal("0.0000"):
            gl_lines.append({
                "account_id": asset.accum_dep_account_id,
                "debit_amount": asset.accumulated_depreciation,
                "credit_amount": Decimal("0.0000"),
                "description": f"Clear Accum Dep on Disposal: {asset.asset_tag}",
            })

        # 3. Credit Fixed Asset account to clear historical acquisition cost
        gl_lines.append({
            "account_id": asset.asset_account_id,
            "debit_amount": Decimal("0.0000"),
            "credit_amount": asset.acquisition_cost,
            "description": f"Deregister Fixed Asset Cost: {asset.asset_tag}",
        })

        # 4. Balancing entry: Gain or Loss
        if gain_loss > Decimal("0.0000"):
            # Gain on Disposal (Credit)
            gl_lines.append({
                "account_id": gain_acc.id,
                "debit_amount": Decimal("0.0000"),
                "credit_amount": gain_loss,
                "description": f"Gain on Asset Disposal: {asset.asset_tag}",
            })
        elif gain_loss < Decimal("0.0000"):
            # Loss on Disposal (Debit)
            loss_amount = abs(gain_loss)
            gl_lines.append({
                "account_id": loss_acc.id,
                "debit_amount": loss_amount,
                "credit_amount": Decimal("0.0000"),
                "description": f"Loss on Asset Disposal: {asset.asset_tag}",
            })

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=disposal_date,
            accounting_date=disposal_date,
            description=f"Fixed Asset Disposal: {asset.asset_tag} ({asset.name})",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"fa_disposal_{asset.id}",
            currency="AED",
            created_by=resolved_actor,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Deregistered asset {asset.asset_tag}; Gain/Loss: {gain_loss}",
            actor_role=resolved_role,
            is_system_origin=True,
        )

        asset.status = AssetStatus.DISPOSED.value
        asset.disposal_date = disposal_date
        asset.disposal_proceeds = proc
        asset.disposal_gain_loss = gain_loss
        asset.disposal_journal_entry_id = posted_journal.id
        db.flush()
        return asset

    @classmethod
    def reconcile_assets_with_gl(
        cls,
        db: Session,
        business_id: str,
        as_of_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Reconcile fixed asset register totals with General Ledger accounts 1500 and 1700.
        """
        ref_date = as_of_date or date.today()

        active_assets = db.execute(
            select(FixedAsset).where(
                and_(
                    FixedAsset.business_id == business_id,
                    FixedAsset.status == AssetStatus.CAPITALIZED.value,
                    FixedAsset.acquisition_date <= ref_date,
                )
            )
        ).scalars().all()

        register_cost = sum((a.acquisition_cost for a in active_assets), Decimal("0.0000"))
        register_accum_dep = Decimal("0.0000")
        for a in active_assets:
            sched_sum = db.execute(
                select(func.sum(DepreciationSchedule.depreciation_amount)).where(
                    and_(
                        DepreciationSchedule.asset_id == a.id,
                        DepreciationSchedule.is_posted == True,
                        DepreciationSchedule.schedule_date <= ref_date,
                    )
                )
            ).scalar()
            if sched_sum is not None:
                register_accum_dep += Decimal(str(sched_sum))
        register_net_book = register_cost - register_accum_dep

        # Query GL Trial Balance
        from app.services.finance.trial_balance_service import TrialBalanceService
        tb = TrialBalanceService.generate_trial_balance(db, business_id, as_of_date=ref_date)

        gl_cost = Decimal("0.0000")
        gl_accum_dep = Decimal("0.0000")

        for l in tb.line_items:
            if l.account_code == cls.ACCOUNT_FIXED_ASSETS:
                gl_cost = l.net_debit
            elif l.account_code == cls.ACCOUNT_ACCUM_DEP:
                gl_accum_dep = l.net_credit

        gl_net_book = gl_cost - gl_accum_dep
        cost_variance = register_cost - gl_cost
        dep_variance = register_accum_dep - gl_accum_dep

        return {
            "business_id": business_id,
            "as_of_date": ref_date.isoformat(),
            "currency": "AED",
            "active_asset_count": len(active_assets),
            "register": {
                "acquisition_cost": str(register_cost),
                "accumulated_depreciation": str(register_accum_dep),
                "net_book_value": str(register_net_book),
            },
            "general_ledger": {
                "account_1500_cost": str(gl_cost),
                "account_1700_accum_dep": str(gl_accum_dep),
                "gl_net_book_value": str(gl_net_book),
            },
            "variances": {
                "cost_variance": str(cost_variance),
                "accum_dep_variance": str(dep_variance),
                "is_reconciled": (cost_variance == Decimal("0.0000") and dep_variance == Decimal("0.0000")),
            },
        }
