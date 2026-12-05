"""Controlled Legacy Pre-028 GL Cutover & Initialization Workflow.

Provides a deterministic, owner-authorized boundary for businesses restored from
before Migration 028 (where operational records exist without a cryptographic GL
ledger chain). Reuses ChartOfAccountsService, OpeningBalanceService,
LedgerService, MakerCheckerService, POSBridgeService, and QualityGateService
without creating any parallel ledger or fabricating historical journal entries.
"""

from calendar import monthrange
from datetime import date
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.expense import Expense
from app.models.finance.opening_balances import OpeningBalanceBatch, OpeningBalanceStatus
from app.models.finance.period import AccountingPeriod
from app.models.sale import Sale
from app.models.tenant import Business
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_integrity import verify_business_ledger_chain
from app.services.finance.ledger_service import record_financial_audit_event
from app.services.finance.opening_balance_service import OpeningBalanceError, OpeningBalanceService
from app.services.finance.pos_bridge_service import POSBridgeService
from app.services.finance.quality_gate_service import QualityGateService

REQUIRED_CONTROL_ACCOUNT_CODES: tuple[str, ...] = ("1010", "1100", "1210", "2010", "3200", "4010")


class LegacyCutoverError(Exception):
    """Raised when legacy GL initialization or cutover preconditions fail."""


class LegacyCutoverService:
    """Orchestrates controlled legacy GL initialization and opening-balance cutover."""

    @classmethod
    def get_cutover_status(cls, db: Session, business_id: str) -> dict[str, Any]:
        """Return explicit legacy GL cutover status and missing evidence for a business."""
        biz = db.get(Business, business_id)
        if not biz:
            raise LegacyCutoverError(f"Business '{business_id}' not found.")

        accounts = ChartOfAccountsService.list_accounts(db, business_id, is_active=True)
        active_codes = {a.account_code for a in accounts}
        missing_control_codes = [c for c in REQUIRED_CONTROL_ACCOUNT_CODES if c not in active_codes]

        open_periods_count = int(
            db.execute(
                select(func.count(AccountingPeriod.id)).where(
                    and_(AccountingPeriod.business_id == business_id, AccountingPeriod.is_closed.is_(False))
                )
            ).scalar()
            or 0
        )
        batches = OpeningBalanceService.list_batches(db, business_id)
        posted_batch = next(
            (b for b in batches if b.status == OpeningBalanceStatus.POSTED.value and b.journal_entry_id),
            None,
        )
        submitted_batch = next((b for b in batches if b.status == OpeningBalanceStatus.SUBMITTED.value), None)
        draft_batch = next((b for b in batches if b.status == OpeningBalanceStatus.DRAFT.value), None)

        recon = POSBridgeService.reconcile_operational_vs_ledger(db, business_id)
        chain = verify_business_ledger_chain(db, business_id)
        qgate = QualityGateService.evaluate_quality_gate(
            db, business_id, gate_type="LEGACY_CUTOVER_STATUS", persist=False
        )

        op_sales_count = int(
            db.execute(select(func.count(Sale.id)).where(Sale.business_id == business_id)).scalar() or 0
        )
        op_expenses_count = int(
            db.execute(select(func.count(Expense.id)).where(Expense.business_id == business_id)).scalar() or 0
        )

        if posted_batch and chain.get("status") == "VALID":
            cutover_status = "CUTOVER_POSTED_VERIFIED"
        elif submitted_batch:
            cutover_status = "OPENING_BALANCE_SUBMITTED"
        elif draft_batch:
            cutover_status = "OPENING_BALANCE_DRAFT"
        elif not missing_control_codes and open_periods_count > 0:
            cutover_status = "COA_INITIALIZED_AWAITING_OPENING_BALANCE"
        else:
            cutover_status = "UNINITIALIZED_PRE_028_GL"

        required_actions: list[str] = []
        if missing_control_codes:
            required_actions.append(f"Initialize COA control accounts: {missing_control_codes}")
        if open_periods_count == 0:
            required_actions.append("Create or open an accounting period covering the owner-approved cutover date.")
        if not posted_batch:
            required_actions.append(
                "Prepare, submit (Maker), and independently approve/post (Checker) owner-authorized opening balances with documentary evidence."
            )

        return {
            "business_id": business_id,
            "business_name": biz.name,
            "currency": biz.currency or "AED",
            "cutover_status": cutover_status,
            "ledger_chain_status": chain.get("status"),
            "reconciliation_status": recon.get("reconciliation_status"),
            "reconciliation_healthy": recon.get("reconciliation_healthy"),
            "quality_gate_status": qgate.overall_status,
            "quality_gate_blocking_reasons": qgate.blocking_reasons,
            "coa_accounts_count": len(accounts),
            "missing_control_codes": missing_control_codes,
            "open_periods_count": open_periods_count,
            "operational_sales_count": op_sales_count,
            "operational_expenses_count": op_expenses_count,
            "active_batch_id": (posted_batch or submitted_batch or draft_batch).id
            if (posted_batch or submitted_batch or draft_batch)
            else None,
            "posted_journal_entry_id": posted_batch.journal_entry_id if posted_batch else None,
            "required_actions": required_actions,
            "historical_records_fabricated": False,
        }

    @classmethod
    def validate_coa_mappings(
        cls,
        db: Session,
        business_id: str,
        account_mappings: dict[str, str] | None = None,
    ) -> dict[str, str]:
        """Validate required control accounts and any owner-supplied account mappings."""
        accounts = ChartOfAccountsService.list_accounts(db, business_id, is_active=True)
        by_code = {a.account_code: a for a in accounts}
        by_id = {a.id: a for a in accounts}

        missing = [c for c in REQUIRED_CONTROL_ACCOUNT_CODES if c not in by_code]
        if missing:
            raise LegacyCutoverError(f"Chart of Accounts missing required active control codes: {missing}")

        resolved: dict[str, str] = {}
        if account_mappings:
            for logical_key, target_ref in account_mappings.items():
                acct = by_id.get(target_ref) or by_code.get(target_ref)
                if not acct or acct.business_id != business_id or not acct.is_active:
                    raise LegacyCutoverError(
                        f"Account mapping '{logical_key}' -> '{target_ref}' is invalid or inactive for business."
                    )
                resolved[logical_key] = acct.id
        return resolved

    @classmethod
    def initialize_coa_and_period(
        cls,
        db: Session,
        business_id: str,
        cutover_date: date,
        actor_id: str,
        actor_role: str,
        account_mappings: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Idempotently initialize default COA, validate mappings, and ensure an open cutover period."""
        biz = db.get(Business, business_id)
        if not biz:
            raise LegacyCutoverError(f"Business '{business_id}' not found.")
        currency = (biz.currency or "AED").upper()

        seeded = ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=currency)
        resolved_mappings = cls.validate_coa_mappings(db, business_id, account_mappings=account_mappings)

        period = db.execute(
            select(AccountingPeriod).where(
                and_(
                    AccountingPeriod.business_id == business_id,
                    AccountingPeriod.start_date <= cutover_date,
                    AccountingPeriod.end_date >= cutover_date,
                )
            )
        ).scalar_one_or_none()
        if period and period.is_closed:
            raise LegacyCutoverError(f"Accounting period '{period.period_code}' covering {cutover_date} is closed.")
        if not period:
            last_day = monthrange(cutover_date.year, cutover_date.month)[1]
            period = AccountingPeriod(
                business_id=business_id,
                period_code=f"{cutover_date.year:04d}-{cutover_date.month:02d}",
                period_name=f"{cutover_date.year:04d}-{cutover_date.month:02d}",
                start_date=date(cutover_date.year, cutover_date.month, 1),
                end_date=date(cutover_date.year, cutover_date.month, last_day),
                is_closed=False,
            )
            db.add(period)
            db.flush()

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="LEGACY_GL_COA_INITIALIZED",
            target_entity="Business",
            target_id=business_id,
            change_summary={
                "cutover_date": cutover_date.isoformat(),
                "period_id": period.id,
                "period_code": period.period_code,
                "coa_accounts_count": len(seeded),
                "validated_mappings": resolved_mappings,
            },
            rationale="Owner-authorized legacy GL COA and cutover accounting period initialization",
        )

        return {
            "business_id": business_id,
            "period_id": period.id,
            "period_code": period.period_code,
            "coa_accounts_count": len(seeded),
            "validated_mappings": resolved_mappings,
            "status": "COA_INITIALIZED_AWAITING_OPENING_BALANCE",
        }

    @classmethod
    def prepare_opening_balances(
        cls,
        db: Session,
        business_id: str,
        opening_date: date,
        lines: list[dict[str, Any]],
        evidence_reference: str,
        source_reference: str,
        created_by: str,
        actor_role: str,
        notes: str | None = None,
        currency: str | None = None,
        account_mappings: dict[str, str] | None = None,
    ) -> OpeningBalanceBatch:
        """Validate COA, evidence, and prevent duplicate submitted/posted cutover batches before drafting."""
        if not evidence_reference or not evidence_reference.strip():
            raise LegacyCutoverError("Documentary evidence_reference is required for legacy opening-balance cutover.")

        biz = db.get(Business, business_id)
        if not biz:
            raise LegacyCutoverError(f"Business '{business_id}' not found.")

        cls.validate_coa_mappings(db, business_id, account_mappings=account_mappings)

        existing_active = db.execute(
            select(OpeningBalanceBatch).where(
                and_(
                    OpeningBalanceBatch.business_id == business_id,
                    OpeningBalanceBatch.status.in_(
                        [OpeningBalanceStatus.SUBMITTED.value, OpeningBalanceStatus.POSTED.value]
                    ),
                )
            )
        ).scalar_one_or_none()
        if existing_active:
            raise LegacyCutoverError(
                f"Duplicate legacy cutover blocked: batch '{existing_active.id}' is already {existing_active.status}."
            )

        effective_currency = (currency or biz.currency or "AED").upper()
        try:
            batch = OpeningBalanceService.create_batch(
                db=db,
                business_id=business_id,
                opening_date=opening_date,
                lines=lines,
                currency=effective_currency,
                source_reference=source_reference,
                evidence_reference=evidence_reference.strip(),
                notes=notes or "Legacy pre-028 GL cutover opening balances",
                created_by=created_by,
            )
        except OpeningBalanceError as exc:
            raise LegacyCutoverError(str(exc)) from exc

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role=actor_role,
            event_category="LEGACY_CUTOVER_PREPARED",
            target_entity="OpeningBalanceBatch",
            target_id=batch.id,
            change_summary={
                "opening_date": opening_date.isoformat(),
                "evidence_reference": evidence_reference.strip(),
                "total_debits": str(batch.total_debits),
                "total_credits": str(batch.total_credits),
            },
            rationale=source_reference or "Legacy pre-028 GL opening balance batch prepared",
        )
        return batch

    @classmethod
    def verify_cutover_reconciliation(
        cls,
        db: Session,
        business_id: str,
        batch_id: str,
    ) -> dict[str, Any]:
        """Verify trial balance, ledger chain, and operational-vs-GL reconciliation after cutover posting."""
        try:
            tb_recon = OpeningBalanceService.reconcile_to_trial_balance(db, business_id, batch_id)
        except OpeningBalanceError as exc:
            raise LegacyCutoverError(str(exc)) from exc

        pos_recon = POSBridgeService.reconcile_operational_vs_ledger(db, business_id)
        chain = verify_business_ledger_chain(db, business_id)
        qgate = QualityGateService.evaluate_quality_gate(
            db, business_id, gate_type="POST_CUTOVER_VERIFICATION", persist=False
        )

        return {
            "business_id": business_id,
            "batch_id": batch_id,
            "trial_balance_reconciliation": tb_recon,
            "operational_reconciliation": pos_recon,
            "ledger_chain_verification": {
                "status": chain.get("status"),
                "posted_entries_count": chain.get("posted_entries_count", 0),
                "last_sequence": chain.get("last_sequence", 0),
                "head_hash": chain.get("head_hash"),
                "errors": chain.get("errors", []),
            },
            "quality_gate_status": qgate.overall_status,
            "quality_gate_blocking_reasons": qgate.blocking_reasons,
            "cutover_verified": bool(
                tb_recon.get("is_reconciled")
                and pos_recon.get("reconciliation_healthy")
                and chain.get("status") == "VALID"
            ),
        }
