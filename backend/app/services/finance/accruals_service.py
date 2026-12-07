"""Accruals and Prepayments Schedule Service (Workstream 1C)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance.account import Account
from app.models.finance.accruals import AccrualPrepaymentSchedule, AccrualScheduleLine
from app.models.finance.journal import JournalSourceType
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    record_financial_audit_event,
)
from app.services.finance.period_service import AccountingPeriodService as PeriodService


class AccrualScheduleError(ValueError):
    """Domain error for Accrual and Prepayment schedules."""


class AccrualsService:
    """Manages period-end accruals (with T+1 reversal) and prepaid expense amortizations."""

    @classmethod
    def create_schedule(
        cls,
        db: Session,
        business_id: str,
        schedule_type: str,
        description: str,
        total_amount: Decimal,
        currency: str,
        start_date: date,
        periods_count: int,
        pl_account_id: str,
        bs_account_id: str,
        evidence_reference: str,
        created_by: str,
    ) -> AccrualPrepaymentSchedule:
        stype = schedule_type.strip().upper()
        if stype not in {"ACCRUAL", "PREPAYMENT"}:
            raise AccrualScheduleError("schedule_type must be ACCRUAL or PREPAYMENT.")
        if stype == "ACCRUAL" and periods_count != 1:
            raise AccrualScheduleError("ACCRUAL schedules must have periods_count=1.")
        if periods_count < 1 or periods_count > 60:
            raise AccrualScheduleError("periods_count must be between 1 and 60.")
        if not evidence_reference or not evidence_reference.strip():
            raise AccrualScheduleError("Supporting evidence_reference is mandatory.")

        amt = Decimal(str(total_amount)).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000"):
            raise AccrualScheduleError("total_amount must be positive.")

        pl_acct = db.get(Account, pl_account_id)
        bs_acct = db.get(Account, bs_account_id)
        if not pl_acct or pl_acct.business_id != business_id:
            raise AccrualScheduleError("P&L account not found for business.")
        if not bs_acct or bs_acct.business_id != business_id:
            raise AccrualScheduleError("Balance Sheet account not found for business.")
        if pl_acct.id == bs_acct.id:
            raise AccrualScheduleError("P&L and Balance Sheet accounts must be distinct.")

        end_date = start_date if periods_count == 1 else cls._add_months(start_date, periods_count - 1)
        sched = AccrualPrepaymentSchedule(
            business_id=business_id,
            schedule_type=stype,
            status="DRAFT",
            description=description.strip(),
            total_amount=amt,
            recognized_amount=Decimal("0.0000"),
            currency=currency.strip().upper(),
            start_date=start_date,
            end_date=end_date,
            periods_count=periods_count,
            pl_account_id=pl_acct.id,
            bs_account_id=bs_acct.id,
            evidence_reference=evidence_reference.strip(),
            created_by=created_by,
        )
        db.add(sched)
        db.flush()

        base_amt = (amt / Decimal(periods_count)).quantize(Decimal("0.0001"))
        allocated = Decimal("0.0000")
        for idx in range(1, periods_count + 1):
            rec_date = start_date if idx == 1 else cls._add_months(start_date, idx - 1)
            line_amt = (amt - allocated) if idx == periods_count else base_amt
            allocated += line_amt
            rev_date = (rec_date + timedelta(days=1)) if stype == "ACCRUAL" else None
            db.add(
                AccrualScheduleLine(
                    schedule_id=sched.id,
                    business_id=business_id,
                    period_number=idx,
                    recognition_date=rec_date,
                    reversal_date=rev_date,
                    amount=line_amt,
                    status="PENDING",
                )
            )
        db.flush()

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role="operator",
            event_category="ACCRUAL_SCHEDULE_CREATED",
            target_entity="AccrualPrepaymentSchedule",
            target_id=sched.id,
            change_summary={"schedule_type": stype, "total_amount": str(amt), "periods_count": periods_count},
            rationale=evidence_reference.strip(),
        )
        return sched

    @classmethod
    def approve_schedule(
        cls,
        db: Session,
        business_id: str,
        schedule_id: str,
        approver_id: str,
        actor_role: str,
        allow_emergency_override: bool = False,
        emergency_reason: str | None = None,
    ) -> AccrualPrepaymentSchedule:
        sched = db.get(AccrualPrepaymentSchedule, schedule_id)
        if not sched or sched.business_id != business_id:
            raise AccrualScheduleError("Schedule not found.")
        if sched.status != "DRAFT":
            raise AccrualScheduleError(f"Schedule must be DRAFT to approve (current: {sched.status}).")

        is_self = MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approver_id,
            actor_role=actor_role,
            record_created_by=sched.created_by,
            record_description=f"{sched.schedule_type} Schedule {sched.id}",
            target_entity="AccrualPrepaymentSchedule",
            target_id=sched.id,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )
        sched.status = "ACTIVE"
        sched.approved_by = approver_id
        sched.approved_at = datetime.now(UTC)
        sched.is_self_approved = is_self
        db.flush()
        return sched

    @classmethod
    def post_schedule_line(
        cls,
        db: Session,
        business_id: str,
        line_id: str,
        actor_id: str,
        actor_role: str,
    ) -> AccrualScheduleLine:
        line = db.get(AccrualScheduleLine, line_id)
        if not line or line.business_id != business_id:
            raise AccrualScheduleError("Schedule line not found.")
        if line.status != "PENDING" or line.journal_entry_id:
            raise AccrualScheduleError(f"Schedule line already processed (status: {line.status}).")

        sched = db.get(AccrualPrepaymentSchedule, line.schedule_id)
        if not sched or sched.status not in {"ACTIVE", "COMPLETED"}:
            raise AccrualScheduleError("Schedule must be ACTIVE before posting lines.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            record_created_by=sched.created_by,
            record_description=f"{sched.schedule_type} Line P{line.period_number}",
            target_entity="AccrualScheduleLine",
            target_id=line.id,
        )

        PeriodService.validate_posting_date(db, business_id, line.recognition_date)

        # DR P&L Expense (pl_account_id), CR Accrued Liability / Prepaid Asset (bs_account_id)
        je_lines = [
            {
                "account_id": sched.pl_account_id,
                "debit_amount": line.amount,
                "credit_amount": Decimal("0.0000"),
                "description": f"{sched.schedule_type} recognition P{line.period_number}: {sched.description}",
            },
            {
                "account_id": sched.bs_account_id,
                "debit_amount": Decimal("0.0000"),
                "credit_amount": line.amount,
                "description": f"{sched.schedule_type} balance sheet offset P{line.period_number}",
            },
        ]
        src_type = (
            JournalSourceType.ACCRUAL.value
            if sched.schedule_type == "ACCRUAL"
            else JournalSourceType.PREPAYMENT.value
        )
        je = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=line.recognition_date,
            accounting_date=line.recognition_date,
            description=f"{sched.schedule_type} P{line.period_number}: {sched.description}",
            lines=je_lines,
            source_type=src_type,
            source_id=f"accrual_line_{line.id}",
            currency=sched.currency,
            created_by=sched.created_by,
        )
        posted = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=je.id,
            posted_by=actor_id,
            actor_role=actor_role,
            rationale=f"Posted {sched.schedule_type} line P{line.period_number}",
            allow_emergency_override=False,
            is_system_origin=False,
        )
        line.journal_entry_id = posted.id
        line.status = "POSTED"
        sched.recognized_amount = (Decimal(str(sched.recognized_amount)) + line.amount).quantize(Decimal("0.0001"))
        if sched.recognized_amount >= sched.total_amount and sched.schedule_type == "PREPAYMENT":
            sched.status = "COMPLETED"
        db.flush()
        return line

    @classmethod
    def reverse_accrual_line(
        cls,
        db: Session,
        business_id: str,
        line_id: str,
        actor_id: str,
        actor_role: str,
    ) -> AccrualScheduleLine:
        line = db.get(AccrualScheduleLine, line_id)
        if not line or line.business_id != business_id:
            raise AccrualScheduleError("Schedule line not found.")
        if line.status != "POSTED" or not line.journal_entry_id or line.reversal_journal_entry_id:
            raise AccrualScheduleError("Line must be POSTED and not already reversed.")
        sched = db.get(AccrualPrepaymentSchedule, line.schedule_id)
        if not sched or sched.schedule_type != "ACCRUAL":
            raise AccrualScheduleError("Only ACCRUAL lines support T+1 accrual reversal.")

        rev_date = line.reversal_date or (line.recognition_date + timedelta(days=1))
        PeriodService.validate_posting_date(db, business_id, rev_date)
        _, rev_je = LedgerService.reverse_entry(
            db=db,
            business_id=business_id,
            entry_id=line.journal_entry_id,
            reversal_date=rev_date,
            reason=f"Accrual T+1 reversal for schedule {sched.id}",
            reversed_by=actor_id,
            actor_role=actor_role,
        )
        line.reversal_journal_entry_id = rev_je.id
        line.status = "REVERSED"
        sched.status = "COMPLETED"
        db.flush()
        return line

    @classmethod
    def list_schedules(cls, db: Session, business_id: str) -> list[dict[str, Any]]:
        schedules = list(
            db.execute(
                select(AccrualPrepaymentSchedule)
                .where(AccrualPrepaymentSchedule.business_id == business_id)
                .order_by(AccrualPrepaymentSchedule.created_at.desc())
            )
            .scalars()
            .all()
        )
        out: list[dict[str, Any]] = []
        for s in schedules:
            lines = list(
                db.execute(
                    select(AccrualScheduleLine)
                    .where(AccrualScheduleLine.schedule_id == s.id)
                    .order_by(AccrualScheduleLine.period_number.asc())
                )
                .scalars()
                .all()
            )
            out.append(
                {
                    "id": s.id,
                    "schedule_type": s.schedule_type,
                    "status": s.status,
                    "description": s.description,
                    "total_amount": str(s.total_amount),
                    "recognized_amount": str(s.recognized_amount),
                    "currency": s.currency,
                    "start_date": s.start_date.isoformat(),
                    "end_date": s.end_date.isoformat(),
                    "periods_count": s.periods_count,
                    "evidence_reference": s.evidence_reference,
                    "lines": [
                        {
                            "id": ln.id,
                            "period_number": ln.period_number,
                            "recognition_date": ln.recognition_date.isoformat(),
                            "reversal_date": ln.reversal_date.isoformat() if ln.reversal_date else None,
                            "amount": str(ln.amount),
                            "status": ln.status,
                            "journal_entry_id": ln.journal_entry_id,
                            "reversal_journal_entry_id": ln.reversal_journal_entry_id,
                        }
                        for ln in lines
                    ],
                }
            )
        return out

    @staticmethod
    def _add_months(d: date, months: int) -> date:
        m = d.month - 1 + months
        y = d.year + m // 12
        m = m % 12 + 1
        day = min(d.day, [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
        return date(y, m, day)
