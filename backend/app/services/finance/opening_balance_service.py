"""Opening Balances Workflow Service for NEXUS Finance Brain (R5)."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.finance.account import Account
from app.models.finance.journal import JournalSourceType
from app.models.finance.opening_balances import (
    OpeningBalanceBatch,
    OpeningBalanceLine,
    OpeningBalanceStatus,
)
from app.models.finance.period import AccountingPeriod
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    record_financial_audit_event,
)
from app.services.finance.trial_balance_service import TrialBalanceService


class OpeningBalanceError(ValueError):
    """Domain error for opening balance workflows."""


class OpeningBalanceService:
    """Manages opening balance batches: Draft -> Submit -> Approve & Post -> Reconcile."""

    @classmethod
    def create_batch(
        cls,
        db: Session,
        business_id: str,
        opening_date: date,
        lines: list[dict[str, Any]],
        period_id: str | None = None,
        currency: str = "AED",
        source_reference: str | None = None,
        evidence_reference: str | None = None,
        notes: str | None = None,
        created_by: str | None = None,
        preserve_unknown_creator: bool = False,
    ) -> OpeningBalanceBatch:
        """Create an opening balance batch in DRAFT status with account validation."""
        if not lines:
            raise OpeningBalanceError("Opening balance batch must contain at least two lines.")

        if period_id:
            period = db.get(AccountingPeriod, period_id)
            if not period or period.business_id != business_id:
                raise OpeningBalanceError(f"Accounting period '{period_id}' not found.")
        else:
            period = db.execute(
                select(AccountingPeriod).where(
                    and_(
                        AccountingPeriod.business_id == business_id,
                        AccountingPeriod.start_date <= opening_date,
                        AccountingPeriod.end_date >= opening_date,
                    )
                )
            ).scalar_one_or_none()
            if not period:
                raise OpeningBalanceError(
                    f"No accounting period covers opening_date {opening_date.isoformat()}."
                )

        if period.is_closed:
            raise OpeningBalanceError(f"Accounting period '{period.period_code}' is closed.")
        if opening_date < period.start_date or opening_date > period.end_date:
            raise OpeningBalanceError(
                f"opening_date {opening_date.isoformat()} lies outside period '{period.period_code}'."
            )

        effective_creator = None if preserve_unknown_creator else created_by
        batch = OpeningBalanceBatch(
            business_id=business_id,
            period_id=period.id,
            opening_date=opening_date,
            currency=currency.upper(),
            status=OpeningBalanceStatus.DRAFT.value,
            source_reference=source_reference,
            evidence_reference=evidence_reference,
            notes=notes,
            created_by=effective_creator,
        )
        db.add(batch)
        db.flush()

        total_dr = Decimal("0.0000")
        total_cr = Decimal("0.0000")
        line_objs: list[OpeningBalanceLine] = []

        for idx, item in enumerate(lines, start=1):
            account = db.get(Account, item["account_id"])
            if not account or account.business_id != business_id:
                raise OpeningBalanceError(f"Line {idx}: Account not found for business.")
            if not account.is_active:
                raise OpeningBalanceError(f"Line {idx}: Account '{account.account_code}' is inactive.")
            if account.currency and account.currency.upper() != batch.currency:
                raise OpeningBalanceError(
                    f"Line {idx}: Account '{account.account_code}' currency ({account.currency}) "
                    f"does not match batch currency ({batch.currency})."
                )

            dr = Decimal(str(item.get("debit_amount", "0"))).quantize(Decimal("0.0001"))
            cr = Decimal(str(item.get("credit_amount", "0"))).quantize(Decimal("0.0001"))
            if dr < 0 or cr < 0:
                raise OpeningBalanceError(f"Line {idx}: Negative amounts are prohibited.")
            if dr > 0 and cr > 0:
                raise OpeningBalanceError(f"Line {idx}: Cannot set both debit and credit.")
            if dr == 0 and cr == 0:
                raise OpeningBalanceError(f"Line {idx}: Amount must be non-zero.")

            total_dr += dr
            total_cr += cr
            line_obj = OpeningBalanceLine(
                batch_id=batch.id,
                business_id=business_id,
                account_id=account.id,
                debit_amount=dr,
                credit_amount=cr,
                source_reference=item.get("source_reference"),
                description=item.get("description"),
            )
            db.add(line_obj)
            line_objs.append(line_obj)

        batch.lines = line_objs
        batch.total_debits = total_dr
        batch.total_credits = total_cr
        db.flush()

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=created_by or "historical_unknown",
            actor_role="operator",
            event_category="OPENING_BALANCE_DRAFT",
            target_entity="OpeningBalanceBatch",
            target_id=batch.id,
            change_summary={
                "opening_date": opening_date.isoformat(),
                "currency": batch.currency,
                "total_debits": str(total_dr),
                "total_credits": str(total_cr),
                "created_by_preserved_unknown": effective_creator is None,
            },
            rationale=source_reference or "Opening balance batch drafted",
        )
        return batch

    @classmethod
    def submit_batch(
        cls,
        db: Session,
        business_id: str,
        batch_id: str,
        submitted_by: str,
        actor_role: str,
    ) -> OpeningBalanceBatch:
        """Validate double-entry balance and submit DRAFT batch for approval."""
        stmt = select(OpeningBalanceBatch).where(
            OpeningBalanceBatch.id == batch_id,
            OpeningBalanceBatch.business_id == business_id,
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        batch = db.execute(stmt).scalar_one_or_none()
        if not batch or batch.business_id != business_id:
            raise OpeningBalanceError("Opening balance batch not found.")
        if batch.status != OpeningBalanceStatus.DRAFT.value:
            raise OpeningBalanceError(f"Cannot submit batch in '{batch.status}' status.")
        if batch.total_debits <= Decimal("0.0000") or batch.total_debits != batch.total_credits:
            raise OpeningBalanceError(
                f"Opening balances must be balanced and non-zero (Dr={batch.total_debits}, Cr={batch.total_credits})."
            )

        batch.status = OpeningBalanceStatus.SUBMITTED.value
        batch.submitted_by = submitted_by
        batch.submitted_at = datetime.now(UTC)
        db.flush()

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=submitted_by,
            actor_role=actor_role,
            event_category="OPENING_BALANCE_SUBMITTED",
            target_entity="OpeningBalanceBatch",
            target_id=batch.id,
            change_summary={
                "total_debits": str(batch.total_debits),
                "total_credits": str(batch.total_credits),
            },
            rationale="Opening balance batch submitted for independent approval",
        )
        return batch

    @classmethod
    def approve_and_post_batch(
        cls,
        db: Session,
        business_id: str,
        batch_id: str,
        approver_id: str,
        actor_role: str,
        allow_emergency_override: bool = False,
        emergency_reason: str | None = None,
    ) -> OpeningBalanceBatch:
        """Approve and atomically post an OPENING_BALANCE journal entry (no duplicate posting)."""
        stmt = select(OpeningBalanceBatch).where(
            OpeningBalanceBatch.id == batch_id,
            OpeningBalanceBatch.business_id == business_id,
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        batch = db.execute(stmt).scalar_one_or_none()
        if not batch or batch.business_id != business_id:
            raise OpeningBalanceError("Opening balance batch not found.")
        if batch.journal_entry_id or batch.status == OpeningBalanceStatus.POSTED.value:
            raise OpeningBalanceError("Opening balance batch has already been posted.")
        if batch.status != OpeningBalanceStatus.SUBMITTED.value:
            raise OpeningBalanceError(
                f"Opening balance batch must be SUBMITTED before posting (current: {batch.status})."
            )
        if batch.total_debits != batch.total_credits or batch.total_debits <= Decimal("0.0000"):
            raise OpeningBalanceError("Opening balance debits must equal credits.")

        # Also check idempotency on JournalEntry source_id
        source_ref = f"opening_balance_batch_{batch.id}"
        existing_je = LedgerService.get_entry_by_source(
            db, business_id, JournalSourceType.OPENING_BALANCE.value, source_ref
        )
        if existing_je:
            raise OpeningBalanceError(
                f"Opening balance journal '{existing_je.entry_number}' already exists for batch."
            )

        # Enforce Maker/Checker separation against known creator (NULL unknown attribution allowed for authorized approver)
        maker_actor = batch.submitted_by or batch.created_by
        is_self = MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approver_id,
            actor_role=actor_role,
            record_created_by=maker_actor,
            record_description=f"OpeningBalanceBatch {batch.id}",
            target_entity="OpeningBalanceBatch",
            target_id=batch.id,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        je_lines = [
            {
                "account_id": ln.account_id,
                "debit_amount": ln.debit_amount,
                "credit_amount": ln.credit_amount,
                "description": ln.description or f"Opening balance ({ln.source_reference or batch.source_reference or 'initial'})",
            }
            for ln in batch.lines
        ]
        je = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=batch.opening_date,
            accounting_date=batch.opening_date,
            description=f"Opening Balance Batch ({batch.opening_date.isoformat()})",
            lines=je_lines,
            source_type=JournalSourceType.OPENING_BALANCE.value,
            source_id=source_ref,
            memo=batch.evidence_reference or batch.source_reference,
            currency=batch.currency,
            created_by=batch.created_by,
        )
        posted_je = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=je.id,
            posted_by=approver_id,
            actor_role=actor_role,
            rationale=f"Approved Opening Balance Batch {batch.id}",
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
            is_system_origin=False,
        )

        now_utc = datetime.now(UTC)
        batch.status = OpeningBalanceStatus.POSTED.value
        batch.approved_by = approver_id
        batch.approved_at = now_utc
        batch.posted_by = approver_id
        batch.posted_at = now_utc
        batch.is_self_approved = is_self
        batch.journal_entry_id = posted_je.id
        db.flush()
        return batch

    @classmethod
    def reject_batch(
        cls,
        db: Session,
        business_id: str,
        batch_id: str,
        rejected_by: str,
        actor_role: str,
        reason: str,
    ) -> OpeningBalanceBatch:
        stmt = select(OpeningBalanceBatch).where(
            OpeningBalanceBatch.id == batch_id,
            OpeningBalanceBatch.business_id == business_id,
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        batch = db.execute(stmt).scalar_one_or_none()
        if not batch or batch.business_id != business_id:
            raise OpeningBalanceError("Opening balance batch not found.")
        if batch.status == OpeningBalanceStatus.POSTED.value:
            raise OpeningBalanceError("Cannot reject an already posted opening balance batch.")
        if not reason or not reason.strip():
            raise OpeningBalanceError("Rejection reason is required.")

        batch.status = OpeningBalanceStatus.REJECTED.value
        batch.rejected_by = rejected_by
        batch.rejection_reason = reason.strip()
        db.flush()

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=rejected_by,
            actor_role=actor_role,
            event_category="OPENING_BALANCE_REJECTED",
            target_entity="OpeningBalanceBatch",
            target_id=batch.id,
            change_summary={"rejection_reason": batch.rejection_reason},
            rationale=batch.rejection_reason,
        )
        return batch

    @classmethod
    def list_batches(cls, db: Session, business_id: str) -> list[OpeningBalanceBatch]:
        return list(
            db.execute(
                select(OpeningBalanceBatch)
                .where(OpeningBalanceBatch.business_id == business_id)
                .order_by(OpeningBalanceBatch.opening_date.desc(), OpeningBalanceBatch.created_at.desc())
            )
            .scalars()
            .all()
        )

    @classmethod
    def reconcile_to_trial_balance(
        cls, db: Session, business_id: str, batch_id: str
    ) -> dict[str, Any]:
        """Reconcile posted opening balance batch lines against opening Trial Balance."""
        batch = db.get(OpeningBalanceBatch, batch_id)
        if not batch or batch.business_id != business_id:
            raise OpeningBalanceError("Opening balance batch not found.")

        tb = TrialBalanceService.generate_trial_balance(
            db, business_id, as_of_date=batch.opening_date, start_date=batch.opening_date
        )
        tb_by_acct = {line.account_id: line for line in tb.line_items}

        variances: list[dict[str, Any]] = []
        matched = True
        for ln in batch.lines:
            tb_ln = tb_by_acct.get(ln.account_id)
            gl_dr = tb_ln.debit_total if tb_ln else Decimal("0.0000")
            gl_cr = tb_ln.credit_total if tb_ln else Decimal("0.0000")
            if batch.status == OpeningBalanceStatus.POSTED.value:
                batch_net = ln.debit_amount - ln.credit_amount
                gl_net = gl_dr - gl_cr
                diff = abs(batch_net - gl_net)
                if diff > Decimal("0.0001"):
                    matched = False
                variances.append({
                    "account_id": ln.account_id,
                    "batch_debit": str(ln.debit_amount),
                    "batch_credit": str(ln.credit_amount),
                    "trial_balance_debit": str(gl_dr),
                    "trial_balance_credit": str(gl_cr),
                    "variance": str(diff),
                })

        return {
            "batch_id": batch.id,
            "status": batch.status,
            "opening_date": batch.opening_date.isoformat(),
            "journal_entry_id": batch.journal_entry_id,
            "is_reconciled": batch.status == OpeningBalanceStatus.POSTED.value and matched and tb.is_balanced,
            "trial_balance_balanced": tb.is_balanced,
            "batch_total_debits": str(batch.total_debits),
            "batch_total_credits": str(batch.total_credits),
            "line_reconciliation": variances,
        }
