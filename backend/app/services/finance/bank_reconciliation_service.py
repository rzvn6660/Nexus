"""Bank Account, CSV Statement Import & Reconciliation Service (R5)."""

import csv
import hashlib
import io
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.finance.account import Account
from app.models.finance.bank_reconciliation import (
    BankReconciliationAudit,
    BankReconciliationSession,
    BankReconciliationSessionStatus,
    BankReconciliationStatus,
    BankStatementImport,
    BankStatementMatch,
    BankStatementTransaction,
    FinanceBankAccount,
)
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    JournalSourceType,
)
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    record_financial_audit_event,
)


class BankReconciliationError(ValueError):
    """Domain error for bank accounts, statement import, and reconciliation."""


class DuplicateStatementImportError(BankReconciliationError):
    """Raised when exact statement file SHA-256 was already imported for bank account."""


class BankReconciliationService:
    """Manages local-first bank accounts, CSV statement imports, matching, and controlled adjustments."""

    REQUIRED_CSV_COLUMNS = frozenset({"transaction_date", "description", "amount"})

    @classmethod
    def create_bank_account(
        cls,
        db: Session,
        business_id: str,
        gl_account_id: str,
        account_name: str,
        bank_name: str,
        currency: str = "AED",
        account_number_last4: str | None = None,
        created_by: str | None = None,
    ) -> FinanceBankAccount:
        gl_acct = db.get(Account, gl_account_id)
        if not gl_acct or gl_acct.business_id != business_id:
            raise BankReconciliationError("Linked GL account not found for business.")
        if not gl_acct.is_active:
            raise BankReconciliationError(f"GL account '{gl_acct.account_code}' is inactive.")
        norm_curr = currency.strip().upper()
        if len(norm_curr) != 3:
            raise BankReconciliationError("Currency must be a 3-letter ISO code.")
        if gl_acct.currency and gl_acct.currency.upper() != norm_curr:
            raise BankReconciliationError(
                f"Bank account currency ({norm_curr}) must match linked GL account currency ({gl_acct.currency})."
            )

        acct = FinanceBankAccount(
            business_id=business_id,
            gl_account_id=gl_acct.id,
            account_name=account_name.strip(),
            bank_name=bank_name.strip(),
            account_number_last4=account_number_last4.strip()[-4:] if account_number_last4 else None,
            currency=norm_curr,
            is_active=True,
            created_by=created_by,
        )
        db.add(acct)
        db.flush()
        return acct

    @classmethod
    def list_bank_accounts(cls, db: Session, business_id: str) -> list[FinanceBankAccount]:
        return list(
            db.execute(
                select(FinanceBankAccount)
                .where(FinanceBankAccount.business_id == business_id)
                .order_by(FinanceBankAccount.created_at.desc())
            )
            .scalars()
            .all()
        )

    @classmethod
    def _txn_fingerprint(
        cls,
        bank_account_id: str,
        tx_date: date,
        amount: Decimal,
        currency: str,
        reference: str | None,
        description: str,
    ) -> str:
        payload = "|".join([
            bank_account_id,
            tx_date.isoformat(),
            f"{amount.quantize(Decimal('0.0001'))}",
            currency.upper(),
            (reference or "").strip().lower(),
            " ".join(description.split()).lower(),
        ])
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @classmethod
    def import_statement_csv(
        cls,
        db: Session,
        business_id: str,
        bank_account_id: str,
        file_name: str,
        csv_content: str,
        imported_by: str | None = None,
    ) -> BankStatementImport:
        """Parse, validate, and idempotently import a local CSV bank statement."""
        bank_acct = db.get(FinanceBankAccount, bank_account_id)
        if not bank_acct or bank_acct.business_id != business_id:
            raise BankReconciliationError("Bank account not found for business.")
        if not csv_content or not csv_content.strip():
            raise BankReconciliationError("Statement CSV file is empty.")

        file_sha = hashlib.sha256(csv_content.encode("utf-8")).hexdigest()
        existing_imp = db.execute(
            select(BankStatementImport).where(
                and_(
                    BankStatementImport.business_id == business_id,
                    BankStatementImport.bank_account_id == bank_account_id,
                    BankStatementImport.file_sha256 == file_sha,
                )
            )
        ).scalar_one_or_none()
        if existing_imp:
            raise DuplicateStatementImportError(
                f"Duplicate statement import rejected: '{file_name}' matches prior import '{existing_imp.id}'."
            )

        reader = csv.DictReader(io.StringIO(csv_content.strip()))
        if not reader.fieldnames:
            raise BankReconciliationError("Statement CSV is missing a header row.")
        headers = {h.strip() for h in reader.fieldnames if h}
        missing = cls.REQUIRED_CSV_COLUMNS - headers
        if missing:
            raise BankReconciliationError(
                f"Unsupported statement CSV format. Missing columns: {sorted(missing)}."
            )

        parsed_rows: list[dict[str, Any]] = []
        for row_num, raw_row in enumerate(reader, start=2):
            row = {k.strip(): (v or "").strip() for k, v in raw_row.items() if k}
            try:
                tx_date = date.fromisoformat(row["transaction_date"])
            except ValueError as exc:
                raise BankReconciliationError(
                    f"Row {row_num}: invalid transaction_date '{row.get('transaction_date')}' (expected YYYY-MM-DD)."
                ) from exc

            val_date: date | None = None
            if row.get("value_date"):
                try:
                    val_date = date.fromisoformat(row["value_date"])
                except ValueError as exc:
                    raise BankReconciliationError(f"Row {row_num}: invalid value_date.") from exc

            desc = row.get("description", "")
            if not desc:
                raise BankReconciliationError(f"Row {row_num}: description is required.")

            try:
                amount = Decimal(row["amount"].replace(",", "")).quantize(Decimal("0.0001"))
            except (InvalidOperation, ValueError) as exc:
                raise BankReconciliationError(f"Row {row_num}: invalid amount '{row.get('amount')}'.") from exc
            if amount == Decimal("0.0000"):
                raise BankReconciliationError(f"Row {row_num}: zero-amount statement line is not allowed.")

            row_curr = (row.get("currency") or bank_acct.currency).upper()
            if row_curr != bank_acct.currency:
                raise BankReconciliationError(
                    f"Row {row_num}: currency '{row_curr}' does not match bank account currency '{bank_acct.currency}'."
                )

            run_bal: Decimal | None = None
            if row.get("running_balance"):
                try:
                    run_bal = Decimal(row["running_balance"].replace(",", "")).quantize(Decimal("0.0001"))
                except (InvalidOperation, ValueError) as exc:
                    raise BankReconciliationError(f"Row {row_num}: invalid running_balance.") from exc

            parsed_rows.append({
                "transaction_date": tx_date,
                "value_date": val_date,
                "reference": row.get("reference") or None,
                "description": desc,
                "amount": amount,
                "currency": row_curr,
                "running_balance": run_bal,
                "fingerprint": cls._txn_fingerprint(
                    bank_account_id, tx_date, amount, row_curr, row.get("reference"), desc
                ),
            })

        if not parsed_rows:
            raise BankReconciliationError("Statement CSV contains no transaction rows.")

        existing_fps = set(
            db.execute(
                select(BankStatementTransaction.transaction_fingerprint).where(
                    BankStatementTransaction.bank_account_id == bank_account_id
                )
            ).scalars().all()
        )
        seen_in_file: set[str] = set()
        dates = [r["transaction_date"] for r in parsed_rows]

        imp = BankStatementImport(
            business_id=business_id,
            bank_account_id=bank_account_id,
            file_name=file_name,
            file_format="CSV",
            file_sha256=file_sha,
            statement_start_date=min(dates),
            statement_end_date=max(dates),
            currency=bank_acct.currency,
            row_count=len(parsed_rows),
            imported_count=0,
            duplicate_skipped_count=0,
            status="COMPLETED",
            imported_by=imported_by,
        )
        db.add(imp)
        db.flush()

        imported = 0
        skipped = 0
        for r in parsed_rows:
            fp = r["fingerprint"]
            if fp in existing_fps or fp in seen_in_file:
                skipped += 1
                continue
            seen_in_file.add(fp)
            db.add(
                BankStatementTransaction(
                    business_id=business_id,
                    bank_account_id=bank_account_id,
                    statement_import_id=imp.id,
                    transaction_date=r["transaction_date"],
                    value_date=r["value_date"],
                    reference=r["reference"],
                    description=r["description"],
                    amount=r["amount"],
                    currency=r["currency"],
                    running_balance=r["running_balance"],
                    transaction_fingerprint=fp,
                    reconciliation_status=BankReconciliationStatus.UNMATCHED.value,
                )
            )
            imported += 1

        imp.imported_count = imported
        imp.duplicate_skipped_count = skipped
        db.flush()
        return imp

    @classmethod
    def list_imports(cls, db: Session, business_id: str, bank_account_id: str) -> list[BankStatementImport]:
        return list(
            db.execute(
                select(BankStatementImport)
                .where(
                    BankStatementImport.business_id == business_id,
                    BankStatementImport.bank_account_id == bank_account_id,
                )
                .order_by(BankStatementImport.created_at.desc())
            )
            .scalars()
            .all()
        )

    @classmethod
    def list_transactions(
        cls,
        db: Session,
        business_id: str,
        bank_account_id: str,
        status_filter: str | None = None,
    ) -> list[BankStatementTransaction]:
        q = select(BankStatementTransaction).where(
            BankStatementTransaction.business_id == business_id,
            BankStatementTransaction.bank_account_id == bank_account_id,
        )
        if status_filter:
            q = q.where(BankStatementTransaction.reconciliation_status == status_filter)
        return list(
            db.execute(
                q.order_by(BankStatementTransaction.transaction_date.desc(), BankStatementTransaction.created_at.desc())
            )
            .scalars()
            .all()
        )

    @classmethod
    def suggest_matches(
        cls,
        db: Session,
        business_id: str,
        bank_account_id: str,
        date_window_days: int = 5,
    ) -> list[dict[str, Any]]:
        """Return evidence-backed ledger match suggestions (NEVER auto-posted or auto-matched)."""
        bank_acct = db.get(FinanceBankAccount, bank_account_id)
        if not bank_acct or bank_acct.business_id != business_id:
            raise BankReconciliationError("Bank account not found for business.")

        unmatched = cls.list_transactions(
            db, business_id, bank_account_id, status_filter=BankReconciliationStatus.UNMATCHED.value
        )
        if not unmatched:
            return []

        already_matched_line_ids = {
            lid
            for lid in db.execute(
                select(BankStatementTransaction.matched_journal_line_id).where(
                    BankStatementTransaction.business_id == business_id,
                    BankStatementTransaction.matched_journal_line_id.is_not(None),
                )
            ).scalars().all()
            if lid
        }

        min_d = min(t.transaction_date for t in unmatched) - timedelta(days=date_window_days)
        max_d = max(t.transaction_date for t in unmatched) + timedelta(days=date_window_days)

        gl_rows = db.execute(
            select(JournalLine, JournalEntry)
            .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .where(
                JournalEntry.business_id == business_id,
                JournalEntry.status == JournalEntryStatus.POSTED.value,
                JournalEntry.currency == bank_acct.currency,
                JournalLine.account_id == bank_acct.gl_account_id,
                JournalEntry.accounting_date >= min_d,
                JournalEntry.accounting_date <= max_d,
            )
        ).all()

        suggestions: list[dict[str, Any]] = []
        for txn in unmatched:
            candidates: list[dict[str, Any]] = []
            for jline, jentry in gl_rows:
                if jline.id in already_matched_line_ids:
                    continue
                net_bank = (jline.debit_amount - jline.credit_amount).quantize(Decimal("0.0001"))
                if net_bank != txn.amount:
                    continue
                day_diff = abs((jentry.accounting_date - txn.transaction_date).days)
                if day_diff > date_window_days:
                    continue

                reasons = [
                    f"Exact amount match ({net_bank} {bank_acct.currency})",
                    f"Same currency ({bank_acct.currency})",
                    f"Posting date within {day_diff}d ({jentry.accounting_date.isoformat()})",
                ]
                score = 0.80 - (day_diff * 0.05)
                if txn.reference and (
                    txn.reference.lower() in (jentry.entry_number or "").lower()
                    or txn.reference.lower() in (jentry.description or "").lower()
                    or txn.reference.lower() in (jentry.source_id or "").lower()
                ):
                    score += 0.18
                    reasons.append(f"Reference '{txn.reference}' corroborated in journal metadata")

                candidates.append({
                    "journal_entry_id": jentry.id,
                    "journal_line_id": jline.id,
                    "entry_number": jentry.entry_number,
                    "accounting_date": jentry.accounting_date.isoformat(),
                    "amount": str(net_bank),
                    "description": jentry.description,
                    "confidence_score": round(min(0.99, max(0.1, score)), 2),
                    "reasons": reasons,
                })
            if candidates:
                candidates.sort(key=lambda c: c["confidence_score"], reverse=True)
                suggestions.append({
                    "bank_transaction_id": txn.id,
                    "transaction_date": txn.transaction_date.isoformat(),
                    "amount": str(txn.amount),
                    "description": txn.description,
                    "candidates": candidates[:5],
                })
        return suggestions

    @classmethod
    def match_transaction(
        cls,
        db: Session,
        business_id: str,
        txn_id: str,
        journal_entry_id: str,
        journal_line_id: str,
        actor_id: str,
        actor_role: str,
    ) -> BankStatementTransaction:
        """Manually confirm a 1-to-1 match between a bank statement line and a posted GL line."""
        txn = db.get(BankStatementTransaction, txn_id)
        if not txn or txn.business_id != business_id:
            raise BankReconciliationError("Bank statement transaction not found.")
        if txn.reconciliation_status != BankReconciliationStatus.UNMATCHED.value:
            raise BankReconciliationError(f"Transaction is already in '{txn.reconciliation_status}' status.")

        bank_acct = db.get(FinanceBankAccount, txn.bank_account_id)
        jentry = db.get(JournalEntry, journal_entry_id)
        jline = db.get(JournalLine, journal_line_id)
        if not bank_acct or not jentry or not jline:
            raise BankReconciliationError("Target journal entry or line not found.")
        if jentry.business_id != business_id or jline.journal_entry_id != jentry.id:
            raise BankReconciliationError("Journal line does not belong to specified business journal.")
        if jentry.status != JournalEntryStatus.POSTED.value:
            raise BankReconciliationError("Only POSTED journal entries can be reconciled.")
        if jline.account_id != bank_acct.gl_account_id:
            raise BankReconciliationError("Journal line does not post to this bank account's GL account.")
        if jentry.currency.upper() != bank_acct.currency.upper():
            raise BankReconciliationError("Currency mismatch between bank transaction and journal entry.")

        net_bank = (jline.debit_amount - jline.credit_amount).quantize(Decimal("0.0001"))
        if net_bank != txn.amount:
            raise BankReconciliationError(
                f"Amount mismatch: bank line ({txn.amount}) != ledger bank movement ({net_bank})."
            )

        conflict = db.execute(
            select(BankStatementTransaction.id).where(
                BankStatementTransaction.business_id == business_id,
                BankStatementTransaction.matched_journal_line_id == jline.id,
            )
        ).scalar_one_or_none()
        if conflict:
            raise BankReconciliationError("Journal line is already matched to another statement transaction.")

        txn.reconciliation_status = BankReconciliationStatus.MATCHED.value
        txn.matched_journal_entry_id = jentry.id
        txn.matched_journal_line_id = jline.id
        txn.matched_by = actor_id
        txn.matched_at = datetime.now(UTC)

        db.add(
            BankReconciliationAudit(
                business_id=business_id,
                bank_transaction_id=txn.id,
                action="MATCHED",
                journal_entry_id=jentry.id,
                journal_line_id=jline.id,
                actor_id=actor_id,
                actor_role=actor_role,
                reason="Manual match confirmed",
            )
        )
        db.flush()
        return txn

    @classmethod
    def unmatch_transaction(
        cls,
        db: Session,
        business_id: str,
        txn_id: str,
        actor_id: str,
        actor_role: str,
        reason: str | None = None,
    ) -> BankStatementTransaction:
        txn = db.get(BankStatementTransaction, txn_id)
        if not txn or txn.business_id != business_id:
            raise BankReconciliationError("Bank statement transaction not found.")
        if txn.reconciliation_status != BankReconciliationStatus.MATCHED.value:
            raise BankReconciliationError("Only MATCHED transactions can be unmatched.")

        locked_session = db.execute(
            select(BankReconciliationSession.id).where(
                BankReconciliationSession.business_id == business_id,
                BankReconciliationSession.bank_account_id == txn.bank_account_id,
                BankReconciliationSession.status == BankReconciliationSessionStatus.APPROVED.value,
                BankReconciliationSession.statement_start_date <= txn.transaction_date,
                BankReconciliationSession.statement_end_date >= txn.transaction_date,
            )
        ).scalar_one_or_none()
        if locked_session:
            raise BankReconciliationError(
                "Cannot unmatch a transaction belonging to an APPROVED reconciliation close period."
            )

        prev_je = txn.matched_journal_entry_id
        prev_jl = txn.matched_journal_line_id
        txn.reconciliation_status = BankReconciliationStatus.UNMATCHED.value
        txn.matched_journal_entry_id = None
        txn.matched_journal_line_id = None
        txn.matched_by = None
        txn.matched_at = None

        multi_matches = db.execute(
            select(BankStatementMatch).where(
                BankStatementMatch.business_id == business_id,
                BankStatementMatch.bank_transaction_id == txn.id,
            )
        ).scalars().all()
        for m in multi_matches:
            db.delete(m)

        db.add(
            BankReconciliationAudit(
                business_id=business_id,
                bank_transaction_id=txn.id,
                action="UNMATCHED",
                journal_entry_id=prev_je,
                journal_line_id=prev_jl,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=reason or "Manual unmatch",
            )
        )
        db.flush()
        return txn

    @classmethod
    def create_adjustment_draft(
        cls,
        db: Session,
        business_id: str,
        txn_id: str,
        adjustment_type: str,
        counterpart_account_code: str | None,
        actor_id: str,
        actor_role: str,
        description: str | None = None,
    ) -> BankStatementTransaction:
        """Draft an adjustment journal for a bank charge or interest (never auto-posted)."""
        txn = db.get(BankStatementTransaction, txn_id)
        if not txn or txn.business_id != business_id:
            raise BankReconciliationError("Bank statement transaction not found.")
        if txn.reconciliation_status != BankReconciliationStatus.UNMATCHED.value:
            raise BankReconciliationError("Adjustment can only be drafted from UNMATCHED status.")
        if txn.adjustment_journal_entry_id:
            raise BankReconciliationError("An adjustment journal already exists for this transaction.")

        norm_type = adjustment_type.strip().upper()
        if norm_type not in {"BANK_CHARGE", "BANK_INTEREST"}:
            raise BankReconciliationError("adjustment_type must be BANK_CHARGE or BANK_INTEREST.")
        if norm_type == "BANK_CHARGE" and txn.amount >= Decimal("0.0000"):
            raise BankReconciliationError("BANK_CHARGE requires a negative (withdrawal) statement amount.")
        if norm_type == "BANK_INTEREST" and txn.amount <= Decimal("0.0000"):
            raise BankReconciliationError("BANK_INTEREST requires a positive (deposit) statement amount.")

        bank_acct = db.get(FinanceBankAccount, txn.bank_account_id)
        assert bank_acct is not None
        default_code = "6060" if norm_type == "BANK_CHARGE" else "4200"
        target_code = counterpart_account_code or default_code
        counterpart = ChartOfAccountsService.get_account_by_code(db, business_id, target_code)
        if not counterpart:
            raise BankReconciliationError(f"Counterpart GL account '{target_code}' not found.")

        abs_amt = abs(txn.amount).quantize(Decimal("0.0001"))
        if norm_type == "BANK_CHARGE":
            lines = [
                {"account_id": counterpart.id, "debit_amount": abs_amt, "credit_amount": Decimal("0.0000"), "description": txn.description},
                {"account_id": bank_acct.gl_account_id, "debit_amount": Decimal("0.0000"), "credit_amount": abs_amt, "description": txn.description},
            ]
        else:
            lines = [
                {"account_id": bank_acct.gl_account_id, "debit_amount": abs_amt, "credit_amount": Decimal("0.0000"), "description": txn.description},
                {"account_id": counterpart.id, "debit_amount": Decimal("0.0000"), "credit_amount": abs_amt, "description": txn.description},
            ]

        je = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=txn.transaction_date,
            accounting_date=txn.transaction_date,
            description=description or f"{norm_type}: {txn.description}",
            lines=lines,
            source_type=JournalSourceType.BANK_ADJUSTMENT.value,
            source_id=f"bank_adj_{txn.id}",
            memo=f"Bank txn {txn.id} ref={txn.reference or 'none'}",
            currency=bank_acct.currency,
            created_by=actor_id,
        )
        txn.reconciliation_status = BankReconciliationStatus.ADJUSTMENT_DRAFTED.value
        txn.adjustment_type = norm_type
        txn.adjustment_journal_entry_id = je.id

        db.add(
            BankReconciliationAudit(
                business_id=business_id,
                bank_transaction_id=txn.id,
                action="ADJUSTMENT_DRAFTED",
                journal_entry_id=je.id,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=f"Drafted {norm_type} adjustment awaiting human approval",
            )
        )
        db.flush()
        return txn

    @classmethod
    def approve_and_post_adjustment(
        cls,
        db: Session,
        business_id: str,
        txn_id: str,
        approver_id: str,
        actor_role: str,
        allow_emergency_override: bool = False,
        emergency_reason: str | None = None,
    ) -> BankStatementTransaction:
        """Confirm and post a drafted bank charge/interest journal under Maker/Checker controls."""
        txn = db.get(BankStatementTransaction, txn_id)
        if not txn or txn.business_id != business_id:
            raise BankReconciliationError("Bank statement transaction not found.")
        if txn.reconciliation_status == BankReconciliationStatus.ADJUSTMENT_POSTED.value:
            raise BankReconciliationError("Bank adjustment has already been posted.")
        if txn.reconciliation_status != BankReconciliationStatus.ADJUSTMENT_DRAFTED.value or not txn.adjustment_journal_entry_id:
            raise BankReconciliationError("Transaction does not have a pending adjustment draft.")

        bank_acct = db.get(FinanceBankAccount, txn.bank_account_id)
        assert bank_acct is not None

        je = db.get(JournalEntry, txn.adjustment_journal_entry_id)
        if not je or je.business_id != business_id:
            raise BankReconciliationError("Adjustment journal entry not found.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approver_id,
            actor_role=actor_role,
            record_created_by=je.created_by,
            record_description=f"BankAdjustment {txn.id}",
            target_entity="BankStatementTransaction",
            target_id=txn.id,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        posted_je = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=je.id,
            posted_by=approver_id,
            actor_role=actor_role,
            rationale=f"Confirmed {txn.adjustment_type} for bank txn {txn.id}",
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
            is_system_origin=False,
        )

        bank_line = next((ln for ln in posted_je.lines if ln.account_id == bank_acct.gl_account_id), None)
        txn.reconciliation_status = BankReconciliationStatus.ADJUSTMENT_POSTED.value
        txn.matched_journal_entry_id = posted_je.id
        txn.matched_journal_line_id = bank_line.id if bank_line else None
        txn.matched_by = approver_id
        txn.matched_at = datetime.now(UTC)

        db.add(
            BankReconciliationAudit(
                business_id=business_id,
                bank_transaction_id=txn.id,
                action="ADJUSTMENT_POSTED",
                journal_entry_id=posted_je.id,
                journal_line_id=bank_line.id if bank_line else None,
                actor_id=approver_id,
                actor_role=actor_role,
                reason=f"Approved & posted {txn.adjustment_type}",
            )
        )
        db.flush()
        return txn

    @classmethod
    def get_reconciliation_summary(
        cls, db: Session, business_id: str, bank_account_id: str
    ) -> dict[str, Any]:
        bank_acct = db.get(FinanceBankAccount, bank_account_id)
        if not bank_acct or bank_acct.business_id != business_id:
            raise BankReconciliationError("Bank account not found for business.")
        txns = cls.list_transactions(db, business_id, bank_account_id)
        matched = [t for t in txns if t.reconciliation_status in (
            BankReconciliationStatus.MATCHED.value,
            BankReconciliationStatus.ADJUSTMENT_POSTED.value,
        )]
        unmatched = [t for t in txns if t.reconciliation_status == BankReconciliationStatus.UNMATCHED.value]
        drafted = [t for t in txns if t.reconciliation_status == BankReconciliationStatus.ADJUSTMENT_DRAFTED.value]
        return {
            "bank_account_id": bank_acct.id,
            "account_name": bank_acct.account_name,
            "currency": bank_acct.currency,
            "total_transactions": len(txns),
            "matched_count": len(matched),
            "unmatched_count": len(unmatched),
            "adjustment_drafted_count": len(drafted),
            "matched_total": str(sum((t.amount for t in matched), Decimal("0.0000"))),
            "unmatched_total": str(sum((t.amount for t in unmatched), Decimal("0.0000"))),
        }

    @classmethod
    def match_transaction_multi(
        cls,
        db: Session,
        business_id: str,
        txn_id: str,
        journal_line_ids: list[str],
        actor_id: str,
        actor_role: str,
    ) -> BankStatementTransaction:
        """Match 1 bank statement transaction to multiple posted GL journal lines (sum must match)."""
        if not journal_line_ids:
            raise BankReconciliationError("At least one journal line ID must be provided.")
        unique_ids = list(dict.fromkeys(journal_line_ids))
        txn = db.get(BankStatementTransaction, txn_id)
        if not txn or txn.business_id != business_id:
            raise BankReconciliationError("Bank statement transaction not found.")
        if txn.reconciliation_status != BankReconciliationStatus.UNMATCHED.value:
            raise BankReconciliationError(f"Transaction is already in '{txn.reconciliation_status}' status.")

        bank_acct = db.get(FinanceBankAccount, txn.bank_account_id)
        if not bank_acct:
            raise BankReconciliationError("Bank account not found.")

        total_net = Decimal("0.0000")
        resolved_lines: list[tuple[JournalEntry, JournalLine, Decimal]] = []
        for jl_id in unique_ids:
            jline = db.get(JournalLine, jl_id)
            if not jline:
                raise BankReconciliationError(f"Journal line '{jl_id}' not found.")
            jentry = db.get(JournalEntry, jline.journal_entry_id)
            if not jentry or jentry.business_id != business_id:
                raise BankReconciliationError("Journal line does not belong to specified business.")
            if jentry.status != JournalEntryStatus.POSTED.value:
                raise BankReconciliationError("Only POSTED journal entries can be reconciled.")
            if jline.account_id != bank_acct.gl_account_id:
                raise BankReconciliationError("Journal line does not post to this bank account's GL account.")
            if jentry.currency.upper() != bank_acct.currency.upper():
                raise BankReconciliationError("Currency mismatch between bank transaction and journal entry.")

            conflict_single = db.execute(
                select(BankStatementTransaction.id).where(
                    BankStatementTransaction.business_id == business_id,
                    BankStatementTransaction.matched_journal_line_id == jline.id,
                )
            ).scalar_one_or_none()
            conflict_multi = db.execute(
                select(BankStatementMatch.id).where(
                    BankStatementMatch.business_id == business_id,
                    BankStatementMatch.journal_line_id == jline.id,
                )
            ).scalar_one_or_none()
            if conflict_single or conflict_multi:
                raise BankReconciliationError(f"Journal line '{jline.id}' is already matched.")

            net_amt = (jline.debit_amount - jline.credit_amount).quantize(Decimal("0.0001"))
            total_net += net_amt
            resolved_lines.append((jentry, jline, net_amt))

        if total_net != txn.amount:
            raise BankReconciliationError(
                f"Multi-match sum ({total_net}) does not equal bank transaction amount ({txn.amount})."
            )

        txn.reconciliation_status = BankReconciliationStatus.MATCHED.value
        txn.matched_journal_entry_id = resolved_lines[0][0].id
        txn.matched_journal_line_id = resolved_lines[0][1].id
        txn.matched_by = actor_id
        txn.matched_at = datetime.now(UTC)

        for jentry, jline, net_amt in resolved_lines:
            db.add(
                BankStatementMatch(
                    business_id=business_id,
                    bank_transaction_id=txn.id,
                    journal_entry_id=jentry.id,
                    journal_line_id=jline.id,
                    matched_amount=net_amt,
                    matched_by=actor_id,
                )
            )

        db.add(
            BankReconciliationAudit(
                business_id=business_id,
                bank_transaction_id=txn.id,
                action="MATCHED_MULTI",
                journal_entry_id=resolved_lines[0][0].id,
                journal_line_id=resolved_lines[0][1].id,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=f"Matched to {len(resolved_lines)} GL lines totaling {total_net}",
            )
        )
        db.flush()
        return txn

    @classmethod
    def exclude_transaction(
        cls,
        db: Session,
        business_id: str,
        txn_id: str,
        actor_id: str,
        actor_role: str,
        reason: str,
    ) -> BankStatementTransaction:
        """Mark an UNMATCHED bank statement line as EXCLUDED with an audit reason."""
        txn = db.get(BankStatementTransaction, txn_id)
        if not txn or txn.business_id != business_id:
            raise BankReconciliationError("Bank statement transaction not found.")
        if txn.reconciliation_status != BankReconciliationStatus.UNMATCHED.value:
            raise BankReconciliationError("Only UNMATCHED transactions can be excluded.")
        txn.reconciliation_status = BankReconciliationStatus.EXCLUDED.value
        db.add(
            BankReconciliationAudit(
                business_id=business_id,
                bank_transaction_id=txn.id,
                action="EXCLUDED",
                actor_id=actor_id,
                actor_role=actor_role,
                reason=reason,
            )
        )
        db.flush()
        return txn

    @classmethod
    def create_reconciliation_session(
        cls,
        db: Session,
        business_id: str,
        bank_account_id: str,
        *,
        statement_start_date: date,
        statement_end_date: date,
        opening_balance: Decimal,
        closing_balance: Decimal,
        notes: str | None = None,
        actor_id: str,
        actor_role: str,
    ) -> BankReconciliationSession:
        """Create a period-end bank reconciliation close session using explicit statement balances."""
        if statement_end_date < statement_start_date:
            raise BankReconciliationError("statement_end_date cannot be before statement_start_date.")
        bank_acct = db.get(FinanceBankAccount, bank_account_id)
        if not bank_acct or bank_acct.business_id != business_id:
            raise BankReconciliationError("Bank account not found for business.")

        overlap = db.execute(
            select(BankReconciliationSession.id).where(
                BankReconciliationSession.business_id == business_id,
                BankReconciliationSession.bank_account_id == bank_account_id,
                BankReconciliationSession.status == BankReconciliationSessionStatus.APPROVED.value,
                BankReconciliationSession.statement_start_date <= statement_end_date,
                BankReconciliationSession.statement_end_date >= statement_start_date,
            )
        ).scalar_one_or_none()
        if overlap:
            raise BankReconciliationError(
                "An APPROVED reconciliation session already overlaps this statement date range."
            )

        gl_lines = db.execute(
            select(JournalLine)
            .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
            .where(
                JournalEntry.business_id == business_id,
                JournalEntry.status == JournalEntryStatus.POSTED.value,
                JournalEntry.accounting_date <= statement_end_date,
                JournalLine.account_id == bank_acct.gl_account_id,
            )
        ).scalars().all()
        gl_book_balance = sum(
            ((l.debit_amount - l.credit_amount) for l in gl_lines),
            Decimal("0.0000"),
        ).quantize(Decimal("0.0001"))

        period_txns = db.execute(
            select(BankStatementTransaction).where(
                BankStatementTransaction.business_id == business_id,
                BankStatementTransaction.bank_account_id == bank_account_id,
                BankStatementTransaction.transaction_date >= statement_start_date,
                BankStatementTransaction.transaction_date <= statement_end_date,
            )
        ).scalars().all()
        matched_count = sum(
            1
            for t in period_txns
            if t.reconciliation_status
            in (BankReconciliationStatus.MATCHED.value, BankReconciliationStatus.ADJUSTMENT_POSTED.value)
        )
        unmatched_count = sum(
            1
            for t in period_txns
            if t.reconciliation_status == BankReconciliationStatus.UNMATCHED.value
        )

        open_bal = Decimal(str(opening_balance)).quantize(Decimal("0.0001"))
        close_bal = Decimal(str(closing_balance)).quantize(Decimal("0.0001"))
        diff = (close_bal - gl_book_balance).quantize(Decimal("0.0001"))

        sess = BankReconciliationSession(
            business_id=business_id,
            bank_account_id=bank_account_id,
            statement_start_date=statement_start_date,
            statement_end_date=statement_end_date,
            opening_balance=open_bal,
            closing_balance=close_bal,
            gl_book_balance=gl_book_balance,
            unreconciled_difference=diff,
            matched_count=matched_count,
            unmatched_count=unmatched_count,
            status=BankReconciliationSessionStatus.DRAFT.value,
            notes=notes,
            created_by=actor_id,
        )
        db.add(sess)
        db.flush()

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="BANK_RECON_SESSION_CREATE",
            target_entity="BankReconciliationSession",
            target_id=sess.id,
            change_summary={
                "bank_account_id": bank_account_id,
                "closing_balance": str(close_bal),
                "gl_book_balance": str(gl_book_balance),
                "unreconciled_difference": str(diff),
            },
            rationale=notes or "Created bank reconciliation close session",
        )
        db.flush()
        return sess

    @classmethod
    def submit_reconciliation_session(
        cls, db: Session, business_id: str, session_id: str, actor_id: str, actor_role: str
    ) -> BankReconciliationSession:
        sess = db.get(BankReconciliationSession, session_id)
        if not sess or sess.business_id != business_id:
            raise BankReconciliationError("Reconciliation session not found.")
        if sess.status != BankReconciliationSessionStatus.DRAFT.value:
            raise BankReconciliationError(f"Session in '{sess.status}' status cannot be submitted.")
        sess.status = BankReconciliationSessionStatus.SUBMITTED.value
        sess.submitted_by = actor_id
        sess.submitted_at = datetime.now(UTC)
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="BANK_RECON_SESSION_SUBMIT",
            target_entity="BankReconciliationSession",
            target_id=sess.id,
            change_summary={"status": sess.status},
            rationale="Submitted bank reconciliation session for approval",
        )
        db.flush()
        return sess

    @classmethod
    def approve_reconciliation_session(
        cls, db: Session, business_id: str, session_id: str, actor_id: str, actor_role: str
    ) -> BankReconciliationSession:
        stmt = select(BankReconciliationSession).where(
            BankReconciliationSession.id == session_id,
            BankReconciliationSession.business_id == business_id,
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        sess = db.execute(stmt).scalar_one_or_none()
        if not sess or sess.business_id != business_id:
            raise BankReconciliationError("Reconciliation session not found.")
        if sess.status not in (
            BankReconciliationSessionStatus.DRAFT.value,
            BankReconciliationSessionStatus.SUBMITTED.value,
        ):
            raise BankReconciliationError(f"Session in '{sess.status}' status cannot be approved.")
        if sess.unmatched_count > 0:
            raise BankReconciliationError(
                f"Cannot approve reconciliation close while {sess.unmatched_count} unmatched transactions remain in the period."
            )

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            record_created_by=sess.submitted_by or sess.created_by,
            record_description=f"Approve Bank Reconciliation {sess.statement_start_date}..{sess.statement_end_date}",
            target_entity="BankReconciliationSession",
            target_id=sess.id,
        )

        sess.status = BankReconciliationSessionStatus.APPROVED.value
        sess.approved_by = actor_id
        sess.approved_at = datetime.now(UTC)
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="BANK_RECON_SESSION_APPROVE",
            target_entity="BankReconciliationSession",
            target_id=sess.id,
            change_summary={
                "closing_balance": str(sess.closing_balance),
                "gl_book_balance": str(sess.gl_book_balance),
                "unreconciled_difference": str(sess.unreconciled_difference),
            },
            rationale="Approved bank reconciliation close session",
        )
        db.flush()
        return sess

    @classmethod
    def reject_reconciliation_session(
        cls,
        db: Session,
        business_id: str,
        session_id: str,
        actor_id: str,
        actor_role: str,
        reason: str,
    ) -> BankReconciliationSession:
        sess = db.get(BankReconciliationSession, session_id)
        if not sess or sess.business_id != business_id:
            raise BankReconciliationError("Reconciliation session not found.")
        if sess.status != BankReconciliationSessionStatus.SUBMITTED.value:
            raise BankReconciliationError("Only SUBMITTED reconciliation sessions can be rejected.")
        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            record_created_by=sess.submitted_by or sess.created_by,
            record_description="Reject Bank Reconciliation Session",
            target_entity="BankReconciliationSession",
            target_id=sess.id,
        )
        sess.status = BankReconciliationSessionStatus.REJECTED.value
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="BANK_RECON_SESSION_REJECT",
            target_entity="BankReconciliationSession",
            target_id=sess.id,
            change_summary={"reason": reason},
            rationale=reason,
        )
        db.flush()
        return sess

    @classmethod
    def list_reconciliation_sessions(
        cls, db: Session, business_id: str, bank_account_id: str
    ) -> list[BankReconciliationSession]:
        return list(
            db.execute(
                select(BankReconciliationSession)
                .where(
                    BankReconciliationSession.business_id == business_id,
                    BankReconciliationSession.bank_account_id == bank_account_id,
                )
                .order_by(BankReconciliationSession.statement_end_date.desc())
            ).scalars().all()
        )

    @classmethod
    def list_bank_audit_events(
        cls, db: Session, business_id: str, bank_account_id: str
    ) -> list[BankReconciliationAudit]:
        return list(
            db.execute(
                select(BankReconciliationAudit)
                .join(
                    BankStatementTransaction,
                    BankStatementTransaction.id == BankReconciliationAudit.bank_transaction_id,
                )
                .where(
                    BankReconciliationAudit.business_id == business_id,
                    BankStatementTransaction.bank_account_id == bank_account_id,
                )
                .order_by(BankReconciliationAudit.created_at.desc())
            ).scalars().all()
        )
