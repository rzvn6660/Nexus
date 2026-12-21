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
from app.models.tenant import Business
from app.services.finance.ledger_integrity import (
    compute_journal_hash_v1,
    compute_journal_hash_v2,
    sign_entry_hash,
)
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    SYSTEM_EXEMPT_SOURCE_TYPES,
    record_financial_audit_event,
)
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
    def resolve_actor_identity(
        actor_id: Optional[str],
        actor_role: Optional[str],
        default_system_actor: str,
        error_cls: type[Exception] = LedgerError,
    ) -> Tuple[str, str]:
        """Validate and normalize actor identity and role without impersonating human roles."""
        if actor_id is not None:
            clean_id = actor_id.strip()
            if not clean_id:
                raise error_cls("Actor identity cannot be blank.")
        else:
            clean_id = default_system_actor

        clean_role = (actor_role or "").strip().lower() or "system"
        return clean_id, clean_role

    @staticmethod
    def _compute_entry_hash(entry: JournalEntry, prev_hash: Optional[str]) -> str:
        """Compute canonical SHA-256 hash (V2 RFC 8785 when chain_sequence & posted_at exist, else V1)."""
        if entry.hash_version == 2 and entry.chain_sequence is not None and entry.posted_at is not None:
            return compute_journal_hash_v2(entry, prev_hash or "GENESIS", entry.chain_sequence)
        return compute_journal_hash_v1(entry, prev_hash)

    @classmethod
    def generate_next_entry_number(cls, db: Session, business_id: str, year: int, offset: int = 0) -> str:
        """Generate a gapless, monotonic entry voucher number e.g. JV-2026-00001."""
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            db.execute(
                select(Business.id).where(Business.id == business_id).with_for_update()
            ).scalar_one_or_none()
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
        actor_role: Optional[str] = None,
        allow_emergency_override: bool = False,
        emergency_reason: Optional[str] = None,
        is_system_origin: Optional[bool] = None,
    ) -> JournalEntry:
        """
        Commit a journal entry to the General Ledger as permanent financial truth.
        Enforces Maker/Checker SoD, acquires tenant lock, assigns V2 RFC 8785 hash + HMAC signature,
        and writes a chained FinancialAuditEvent.
        """
        resolved_actor, resolved_role = cls.resolve_actor_identity(
            actor_id=posted_by,
            actor_role=actor_role,
            default_system_actor="system_ledger_service",
            error_cls=LedgerError,
        )
        entry = cls.get_entry_by_id(db, business_id, entry_id)
        if not entry:
            raise LedgerError(f"Journal entry '{entry_id}' not found.")
        if entry.status == JournalEntryStatus.POSTED.value:
            return entry
        if entry.status == JournalEntryStatus.REVERSED.value:
            raise LedgerMutationError("Cannot re-post a reversed journal entry.")

        # Execute full pre-flight validation
        cls.validate_entry(db, business_id, entry_id)

        # Acquire tenant-level lock on PostgreSQL before reading chain head or checking SoD
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            db.execute(
                select(Business.id).where(Business.id == business_id).with_for_update()
            ).scalar_one_or_none()

        system_origin = (
            is_system_origin
            if is_system_origin is not None
            else (entry.source_type in SYSTEM_EXEMPT_SOURCE_TYPES or resolved_actor.startswith("system_"))
        )
        is_self_approved = MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            record_created_by=entry.created_by,
            record_description=f"Journal {entry.entry_number}",
            target_entity="JournalEntry",
            target_id=entry.id,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
            is_system_origin=system_origin,
        )

        # Retrieve preceding posted entry for monotonic chain_sequence and hash chaining
        prev_entry = db.execute(
            select(JournalEntry)
            .where(
                and_(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status.in_([JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]),
                )
            )
            .order_by(
                JournalEntry.chain_sequence.desc().nullslast(),
                JournalEntry.posted_at.desc(),
                JournalEntry.created_at.desc(),
            )
            .limit(1)
        ).scalars().first()

        next_seq = (prev_entry.chain_sequence or 0) + 1 if prev_entry else 1
        prev_hash = prev_entry.entry_hash if prev_entry and prev_entry.entry_hash else "GENESIS"

        entry.chain_sequence = next_seq
        entry.prev_hash = prev_hash
        entry.hash_version = 2
        entry.status = JournalEntryStatus.POSTED.value
        entry.posted_at = datetime.now(timezone.utc)
        entry.posted_by = resolved_actor
        entry.is_self_approved = is_self_approved
        entry.entry_hash = compute_journal_hash_v2(entry, prev_hash, next_seq)

        sig_hex, key_id, sig_alg = sign_entry_hash(db, business_id, entry.entry_hash)
        entry.signature_hex = sig_hex
        entry.signature_key_id = key_id
        entry.signature_algorithm = sig_alg

        # Record chained financial audit event
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="JOURNAL_POST",
            target_entity="JournalEntry",
            target_id=entry.id,
            change_summary={
                "entry_number": entry.entry_number,
                "accounting_date": entry.accounting_date.isoformat(),
                "total_debit": str(entry.total_debit),
                "total_credit": str(entry.total_credit),
                "chain_sequence": entry.chain_sequence,
                "hash_version": entry.hash_version,
                "entry_hash": entry.entry_hash,
                "prev_hash": entry.prev_hash,
                "signature_key_id": entry.signature_key_id,
                "is_self_approved": entry.is_self_approved,
            },
            rationale=rationale or entry.description,
        )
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
        actor_role: Optional[str] = None,
    ) -> Tuple[JournalEntry, JournalEntry]:
        """
        Compensate a POSTED journal entry by creating and posting an equal-and-opposite
        reversal entry. Retains permanent links between the original and reversal entry.
        Returns (original_entry, reversal_entry).
        """
        resolved_actor, resolved_role = cls.resolve_actor_identity(
            actor_id=reversed_by,
            actor_role=actor_role,
            default_system_actor="system_ledger_service",
            error_cls=LedgerError,
        )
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
            created_by=resolved_actor,
        )

        # Link reversal_of_id BEFORE posting so V2 canonical hash covers it
        reversal_entry.reversal_of_id = original.id

        # Post the reversal entry
        reversal_entry = cls.post_entry(
            db=db,
            business_id=business_id,
            entry_id=reversal_entry.id,
            posted_by=resolved_actor,
            rationale=f"Automated reversal of {original.entry_number}",
            actor_role=resolved_role,
            is_system_origin=True,
        )

        # Cross-link original entry
        original.status = JournalEntryStatus.REVERSED.value
        original.reversed_by_id = reversal_entry.id

        # Record audit log
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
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
