"""General Ledger Service for NEXUS Finance Brain (Phase 4A).

Implements the 10-Point Accounting Integrity Framework, Journal Lifecycle
(DRAFT -> VALIDATED -> POSTED -> REVERSED), tamper-evident cryptographic hash chaining,
immutability safeguards, and exact decimal arithmetic.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from app.models.finance.account import Account
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    JournalSourceType,
)
from app.models.finance.period import AccountingPeriod
from app.services.finance.period_service import (
    AccountingPeriodService,
    PeriodClosedError,
)


class LedgerError(Exception):
    """Base exception for general ledger violations."""
    pass


class LedgerImbalanceError(LedgerError):
    """Raised when sum of debits does not equal sum of credits."""
    pass


class LedgerMutationError(LedgerError):
    """Raised when attempting to modify or delete a POSTED or REVERSED journal entry."""
    pass


class LedgerValidationError(LedgerError):
    """Raised when pre-flight validation checks fail."""
    pass


class LedgerService:
    """
    Core double-entry journal posting and general ledger management service.
    """

    @staticmethod
    def _compute_entry_hash(entry: JournalEntry, prev_hash: Optional[str]) -> str:
        """
        Compute an RFC 8785 canonical SHA-256 hash across the entry header and lines.
        Creates an immutable, tamper-evident hash chain.
        """
        payload = {
            "business_id": entry.business_id,
            "entry_number": entry.entry_number,
            "accounting_date": entry.accounting_date.isoformat(),
            "currency": entry.currency,
            "total_debit": str(entry.total_debit),
            "total_credit": str(entry.total_credit),
            "prev_hash": prev_hash or "GENESIS",
            "lines": [
                {
                    "line_number": line.line_number,
                    "account_id": line.account_id,
                    "debit_amount": str(line.debit_amount),
                    "credit_amount": str(line.credit_amount),
                }
                for line in sorted(entry.lines, key=lambda l: l.line_number)
            ],
        }
        canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

    @classmethod
    def generate_next_entry_number(cls, db: Session, business_id: str, year: int, offset: int = 0) -> str:
        """Generate a gapless, monotonic entry voucher number e.g. JV-2026-00001."""
        prefix = f"JV-{year:04d}-"
        count = db.execute(
            select(func.count(JournalEntry.id)).where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.entry_number.like(f"{prefix}%"),
                )
            )
        ).scalar() or 0
        return f"{prefix}{count + 1 + offset:05d}"

    @classmethod
    def create_journal_entry(
        cls,
        db: Session,
        business_id: str,
        entry_date: date,
        accounting_date: date,
        description: str,
        lines: List[Dict[str, Any]],
        entry_number: Optional[str] = None,
        source_type: str = JournalSourceType.MANUAL.value,
        source_id: Optional[str] = None,
        memo: Optional[str] = None,
        currency: str = "AED",
        created_by: Optional[str] = None,
        auto_validate: bool = False,
    ) -> JournalEntry:
        """
        Create a new journal entry in DRAFT status with lines.
        Each line dict must contain: account_id, debit_amount, credit_amount, and optional description.
        """
        if not business_id or not business_id.strip():
            raise LedgerValidationError("business_id is required.")
        if not description or not description.strip():
            raise LedgerValidationError("description is required.")
        if not lines or len(lines) < 2:
            raise LedgerValidationError("A journal entry must contain at least two non-zero lines.")

        if not entry_number:
            for attempt in range(50):
                cand = cls.generate_next_entry_number(db, business_id, accounting_date.year, offset=attempt)
                existing = db.execute(
                    select(JournalEntry.id).where(
                        and_(
                            JournalEntry.business_id == business_id,
                            JournalEntry.entry_number == cand,
                        )
                    )
                ).scalar_one_or_none()
                if not existing:
                    entry_number = cand
                    break
            if not entry_number:
                entry_number = cls.generate_next_entry_number(db, business_id, accounting_date.year)

        # Validate period exists
        period = AccountingPeriodService.get_or_create_monthly_period(db, business_id, accounting_date)

        entry = JournalEntry(
            business_id=business_id,
            entry_number=entry_number,
            entry_date=entry_date,
            accounting_date=accounting_date,
            status=JournalEntryStatus.DRAFT.value,
            currency=currency,
            source_type=source_type,
            source_id=source_id,
            description=description.strip(),
            memo=memo,
            period_id=period.id,
            created_by=created_by,
        )
        db.add(entry)
        db.flush()

        # Build lines
        line_objs: List[JournalLine] = []
        for idx, line_data in enumerate(lines, start=1):
            account_id = line_data.get("account_id")
            debit_raw = line_data.get("debit_amount", Decimal("0.0000"))
            credit_raw = line_data.get("credit_amount", Decimal("0.0000"))
            
            debit = Decimal(str(debit_raw)).quantize(Decimal("0.0001"))
            credit = Decimal(str(credit_raw)).quantize(Decimal("0.0001"))

            if debit < Decimal("0.0000") or credit < Decimal("0.0000"):
                raise LedgerValidationError(f"Line {idx}: Negative amounts are strictly prohibited.")
            if debit > 0 and credit > 0:
                raise LedgerValidationError(f"Line {idx}: Cannot have both debit and credit on the same line.")
            if debit == 0 and credit == 0:
                raise LedgerValidationError(f"Line {idx}: Line cannot have both zero debit and zero credit.")

            line_obj = JournalLine(
                journal_entry_id=entry.id,
                business_id=business_id,
                account_id=account_id,
                line_number=idx,
                debit_amount=debit,
                credit_amount=credit,
                description=line_data.get("description"),
                memo=line_data.get("memo"),
            )
            db.add(line_obj)
            line_objs.append(line_obj)

        entry.lines = line_objs
        entry.recompute_totals()
        db.flush()

        if auto_validate:
            cls.validate_entry(db, business_id, entry.id)

        return entry

    @classmethod
    def get_entry_by_id(cls, db: Session, business_id: str, entry_id: str) -> Optional[JournalEntry]:
        """Fetch a journal entry with business isolation."""
        return db.execute(
            select(JournalEntry).where(
                and_(
                    JournalEntry.id == entry_id,
                    JournalEntry.business_id == business_id,
                )
            )
        ).scalar_one_or_none()

    @classmethod
    def get_entry_by_source(cls, db: Session, business_id: str, source_type: str, source_id: str) -> Optional[JournalEntry]:
        """Fetch an entry by upstream source reference (for idempotency checks)."""
        return db.execute(
            select(JournalEntry).where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.source_type == source_type,
                    JournalEntry.source_id == str(source_id),
                )
            )
        ).scalars().first()

    @classmethod
    def update_draft_entry(
        cls,
        db: Session,
        business_id: str,
        entry_id: str,
        description: Optional[str] = None,
        memo: Optional[str] = None,
        lines: Optional[List[Dict[str, Any]]] = None,
    ) -> JournalEntry:
        """Update a DRAFT journal entry. POSTED or REVERSED entries cannot be modified."""
        entry = cls.get_entry_by_id(db, business_id, entry_id)
        if not entry:
            raise LedgerError(f"Journal entry '{entry_id}' not found.")
        if entry.status in (JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value):
            raise LedgerMutationError(f"Cannot edit journal entry in '{entry.status}' status. Accounting entries are immutable.")

        if description is not None:
            entry.description = description.strip()
        if memo is not None:
            entry.memo = memo

        if lines is not None:
            if len(lines) < 2:
                raise LedgerValidationError("A journal entry must contain at least two lines.")
            # Remove existing lines
            for old_line in list(entry.lines):
                db.delete(old_line)
            db.flush()

            # Insert replacement lines
            new_lines = []
            for idx, line_data in enumerate(lines, start=1):
                debit = Decimal(str(line_data.get("debit_amount", 0))).quantize(Decimal("0.0001"))
                credit = Decimal(str(line_data.get("credit_amount", 0))).quantize(Decimal("0.0001"))
                if debit < 0 or credit < 0:
                    raise LedgerValidationError(f"Line {idx}: Negative amounts prohibited.")
                if debit > 0 and credit > 0:
                    raise LedgerValidationError(f"Line {idx}: Polarity conflict.")
                new_line = JournalLine(
                    journal_entry_id=entry.id,
                    business_id=business_id,
                    account_id=line_data["account_id"],
                    line_number=idx,
                    debit_amount=debit,
                    credit_amount=credit,
                    description=line_data.get("description"),
                )
                db.add(new_line)
                new_lines.append(new_line)
            entry.lines = new_lines

        entry.recompute_totals()
        entry.status = JournalEntryStatus.DRAFT.value
        db.flush()
        return entry

    @classmethod
    def delete_draft_entry(cls, db: Session, business_id: str, entry_id: str) -> None:
        """Delete a DRAFT entry. POSTED or REVERSED entries cannot be deleted."""
        entry = cls.get_entry_by_id(db, business_id, entry_id)
        if not entry:
            raise LedgerError(f"Journal entry '{entry_id}' not found.")
        if entry.status in (JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value):
            raise LedgerMutationError(f"Cannot delete journal entry in '{entry.status}' status. Permanent ledger truth cannot be deleted.")

        db.delete(entry)
        db.flush()

    @classmethod
    def validate_entry(cls, db: Session, business_id: str, entry_id: str) -> JournalEntry:
        """
        Execute pre-flight checks against the 10-Point Integrity Framework:
        1. Mathematical balance (Total Dr == Total Cr)
        2. At least two active lines
        3. All accounts exist, are active, and belong to the same business
        4. Period is open for accounting_date
        """
        entry = cls.get_entry_by_id(db, business_id, entry_id)
        if not entry:
            raise LedgerError(f"Journal entry '{entry_id}' not found.")
        if entry.status in (JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value):
            return entry

        entry.recompute_totals()

        # Check line count
        if len(entry.lines) < 2:
            raise LedgerValidationError("Voucher must contain at least two non-zero lines.")

        # Check exact mathematical balance
        if entry.total_debit != entry.total_credit:
            diff = abs(entry.total_debit - entry.total_credit)
            raise LedgerImbalanceError(
                f"Journal {entry.entry_number} is unbalanced! Debits: {entry.total_debit}, "
                f"Credits: {entry.total_credit}, Imbalance: {diff}"
            )
        if entry.total_debit <= Decimal("0.0000"):
            raise LedgerValidationError("Total transaction value must be strictly positive.")

        # Check account validity
        for line in entry.lines:
            acc = db.execute(
                select(Account).where(
                    and_(
                        Account.id == line.account_id,
                        Account.business_id == business_id,
                    )
                )
            ).scalar_one_or_none()
            if not acc:
                raise LedgerValidationError(f"Line {line.line_number}: Account '{line.account_id}' does not exist in business '{business_id}'.")
            if not acc.is_active:
                raise LedgerValidationError(f"Line {line.line_number}: Account '{acc.account_code} - {acc.account_name}' is inactive.")

        # Check period status
        AccountingPeriodService.validate_posting_date(db, business_id, entry.accounting_date)

        entry.status = JournalEntryStatus.VALIDATED.value
        db.flush()
        return entry

    @classmethod
    def post_entry(
        cls,
        db: Session,
        business_id: str,
        entry_id: str,
        posted_by: Optional[str] = None,
        rationale: Optional[str] = None,
    ) -> JournalEntry:
        """
        Commit a journal entry to the General Ledger as permanent financial truth.
        Verifies balance, period state, updates hash chain, and writes audit event.
        """
        entry = cls.get_entry_by_id(db, business_id, entry_id)
        if not entry:
            raise LedgerError(f"Journal entry '{entry_id}' not found.")
        if entry.status == JournalEntryStatus.POSTED.value:
            return entry
        if entry.status == JournalEntryStatus.REVERSED.value:
            raise LedgerMutationError("Cannot re-post a reversed journal entry.")

        # Execute full pre-flight validation
        cls.validate_entry(db, business_id, entry_id)

        # Retrieve preceding posted entry for cryptographic hash chaining
        prev_entry = db.execute(
            select(JournalEntry)
            .where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_([JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]),
                )
            )
            .order_by(JournalEntry.posted_at.desc(), JournalEntry.created_at.desc())
        ).scalars().first()

        prev_hash = prev_entry.entry_hash if prev_entry else "GENESIS"
        entry.prev_hash = prev_hash
        entry.entry_hash = cls._compute_entry_hash(entry, prev_hash)

        entry.status = JournalEntryStatus.POSTED.value
        entry.posted_at = datetime.now(timezone.utc)
        entry.posted_by = posted_by

        # Record financial audit event
        audit = FinancialAuditEvent(
            business_id=business_id,
            actor_id=posted_by or "system",
            actor_role="owner",
            event_category="JOURNAL_POST",
            target_entity="JournalEntry",
            target_id=entry.id,
            change_summary={
                "entry_number": entry.entry_number,
                "accounting_date": entry.accounting_date.isoformat(),
                "total_debit": str(entry.total_debit),
                "total_credit": str(entry.total_credit),
                "entry_hash": entry.entry_hash,
                "prev_hash": entry.prev_hash,
            },
            rationale=rationale or entry.description,
        )
        db.add(audit)
        db.flush()
        return entry

    @classmethod
    def reverse_entry(
        cls,
        db: Session,
        business_id: str,
        entry_id: str,
        reversal_date: Optional[date] = None,
        reason: Optional[str] = None,
        reversed_by: Optional[str] = None,
    ) -> Tuple[JournalEntry, JournalEntry]:
        """
        Compensate a POSTED journal entry by creating and posting an equal-and-opposite
        reversal entry. Retains permanent links between the original and reversal entry.
        Returns (original_entry, reversal_entry).
        """
        original = cls.get_entry_by_id(db, business_id, entry_id)
        if not original:
            raise LedgerError(f"Journal entry '{entry_id}' not found.")
        if original.status != JournalEntryStatus.POSTED.value:
            raise LedgerError(f"Cannot reverse entry in '{original.status}' status. Only POSTED entries can be reversed.")
        if original.reversed_by_id:
            raise LedgerError(f"Entry {original.entry_number} has already been reversed by {original.reversed_by_id}.")

        rev_date = reversal_date or original.accounting_date
        rev_number = f"REV-{original.entry_number}"

        # Invert lines (swap debits and credits)
        reversal_lines = []
        for line in original.lines:
            reversal_lines.append({
                "account_id": line.account_id,
                "debit_amount": line.credit_amount,   # Invert!
                "credit_amount": line.debit_amount,  # Invert!
                "description": f"Reversal of {original.entry_number} line {line.line_number}",
            })

        reversal_entry = cls.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=rev_date,
            accounting_date=rev_date,
            description=f"Compensating reversal of {original.entry_number}: {reason or 'Correction'}",
            lines=reversal_lines,
            entry_number=rev_number,
            source_type=JournalSourceType.REVERSAL.value,
            source_id=original.id,
            memo=f"Reverses entry {original.entry_number} (ID: {original.id})",
            created_by=reversed_by,
        )

        # Post the reversal entry
        reversal_entry = cls.post_entry(
            db=db,
            business_id=business_id,
            entry_id=reversal_entry.id,
            posted_by=reversed_by,
            rationale=f"Automated reversal of {original.entry_number}",
        )

        # Cross-link original entry
        original.status = JournalEntryStatus.REVERSED.value
        original.reversed_by_id = reversal_entry.id
        reversal_entry.reversal_of_id = original.id

        # Record audit log
        audit = FinancialAuditEvent(
            business_id=business_id,
            actor_id=reversed_by or "system",
            actor_role="owner",
            event_category="JOURNAL_REVERSAL",
            target_entity="JournalEntry",
            target_id=original.id,
            change_summary={
                "original_entry": original.entry_number,
                "reversal_entry": reversal_entry.entry_number,
                "reason": reason or "Correction",
            },
            rationale=reason or f"Reversed via {reversal_entry.entry_number}",
        )
        db.add(audit)
        db.flush()

        return original, reversal_entry

    @classmethod
    def list_entries(
        cls,
        db: Session,
        business_id: str,
        status: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        source_type: Optional[str] = None,
    ) -> List[JournalEntry]:
        """Query journal entries with filtering."""
        query = select(JournalEntry).where(JournalEntry.business_id == business_id)
        if status:
            query = query.where(JournalEntry.status == status)
        if start_date:
            query = query.where(JournalEntry.accounting_date >= start_date)
        if end_date:
            query = query.where(JournalEntry.accounting_date <= end_date)
        if source_type:
            query = query.where(JournalEntry.source_type == source_type)
        query = query.order_by(JournalEntry.accounting_date, JournalEntry.entry_number)
        return list(db.execute(query).scalars().all())
