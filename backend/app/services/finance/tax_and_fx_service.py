"""Tax Policy Management, Dated FX Rates & Period-End Revaluation Service (R5)."""

import hashlib
import json
import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.finance.account import Account
from app.models.finance.bank_reconciliation import (
    BankStatementTransaction,
    FinanceBankAccount,
)
from app.models.finance.journal import JournalSourceType
from app.models.finance.payables import BillStatus, VendorBill
from app.models.finance.period import AccountingPeriod
from app.models.finance.receivables import Invoice, InvoiceStatus
from app.models.finance.tax_and_fx import (
    FxExchangeRate,
    FxRevaluationRun,
    TaxPolicy,
    TaxPolicySigningKey,
)
from app.models.tenant import Business
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    record_financial_audit_event,
)
from app.services.finance.period_service import AccountingPeriodService as PeriodService


class TaxAndFxError(ValueError):
    """Domain error for Tax Policy and FX workflows."""


class TaxAndFxConflictError(TaxAndFxError):
    """Conflict error for duplicate Tax Policy or FX records."""


class TaxAndFxService:
    """Manages versioned tax policies, explicit FX rate provenance, and FX revaluation."""

    # ------------------------------------------------------------------
    # TAX POLICY MANAGEMENT & CALCULATION
    # ------------------------------------------------------------------

    @classmethod
    def create_tax_policy(
        cls,
        db: Session,
        business_id: str,
        policy_code: str,
        jurisdiction: str,
        tax_type: str,
        name: str,
        rate: Decimal,
        effective_from: date,
        effective_to: date | None = None,
        is_inclusive: bool = False,
        is_exempt: bool = False,
        output_tax_account_code: str = "2210",
        input_tax_account_code: str = "2220",
        evidence_reference: str | None = None,
        created_by: str | None = None,
    ) -> TaxPolicy:
        code_norm = policy_code.strip().upper()
        jur_norm = jurisdiction.strip().upper()
        type_norm = tax_type.strip().upper()
        if not code_norm or not jur_norm or not type_norm:
            raise TaxAndFxError("policy_code, jurisdiction, and tax_type are required.")

        dec_rate = Decimal(str(rate)).quantize(Decimal("0.000001"))
        if dec_rate < Decimal(0) or dec_rate > Decimal(1):
            raise TaxAndFxError("Tax rate must be expressed as a decimal between 0 and 1 (e.g. 0.05 for 5%).")
        if (is_exempt or type_norm in {"EXEMPT", "ZERO_RATED"}) and dec_rate != Decimal(0):
            raise TaxAndFxError("Exempt or zero-rated tax policy must have rate = 0.")
        if effective_to and effective_to < effective_from:
            raise TaxAndFxError("effective_to cannot precede effective_from.")

        for acct_code in (output_tax_account_code, input_tax_account_code):
            if not ChartOfAccountsService.get_account_by_code(db, business_id, acct_code):
                raise TaxAndFxError(f"Tax GL account '{acct_code}' not found for business.")

        max_ver = db.execute(
            select(TaxPolicy.version)
            .where(TaxPolicy.business_id == business_id, TaxPolicy.policy_code == code_norm)
            .order_by(TaxPolicy.version.desc())
        ).scalars().first()
        next_version = (max_ver or 0) + 1

        policy = TaxPolicy(
            business_id=business_id,
            policy_code=code_norm,
            version=next_version,
            jurisdiction=jur_norm,
            tax_type=type_norm,
            name=name.strip(),
            rate=dec_rate,
            is_inclusive=is_inclusive,
            is_exempt=is_exempt or type_norm == "EXEMPT",
            effective_from=effective_from,
            effective_to=effective_to,
            output_tax_account_code=output_tax_account_code,
            input_tax_account_code=input_tax_account_code,
            evidence_reference=evidence_reference,
            is_active=True,
            created_by=created_by,
        )
        db.add(policy)
        db.flush()

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=created_by or "system_tax_service",
            actor_role="operator",
            event_category="TAX_POLICY_CREATED",
            target_entity="TaxPolicy",
            target_id=policy.id,
            change_summary={
                "policy_code": code_norm,
                "version": next_version,
                "jurisdiction": jur_norm,
                "tax_type": type_norm,
                "rate": str(dec_rate),
                "effective_from": effective_from.isoformat(),
            },
            rationale=evidence_reference or f"Created versioned tax policy {code_norm} v{next_version}",
        )
        return policy

    @classmethod
    def list_tax_policies(cls, db: Session, business_id: str) -> list[TaxPolicy]:
        return list(
            db.execute(
                select(TaxPolicy)
                .where(TaxPolicy.business_id == business_id)
                .order_by(TaxPolicy.jurisdiction, TaxPolicy.policy_code, TaxPolicy.version.desc())
            )
            .scalars()
            .all()
        )

    @classmethod
    def resolve_applicable_policy(
        cls,
        db: Session,
        business_id: str,
        jurisdiction: str,
        tax_type: str,
        as_of_date: date,
    ) -> TaxPolicy | None:
        """Find active versioned tax policy for jurisdiction, type, and effective date (excluding revoked keys)."""
        candidates = (
            db.execute(
                select(TaxPolicy)
                .where(
                    TaxPolicy.business_id == business_id,
                    TaxPolicy.jurisdiction == jurisdiction.strip().upper(),
                    TaxPolicy.tax_type == tax_type.strip().upper(),
                    TaxPolicy.is_active.is_(True),
                    TaxPolicy.effective_from <= as_of_date,
                    or_(TaxPolicy.effective_to.is_(None), TaxPolicy.effective_to >= as_of_date),
                )
                .order_by(TaxPolicy.effective_from.desc(), TaxPolicy.version.desc())
            )
            .scalars()
            .all()
        )
        for cand in candidates:
            if cand.key_id:
                key_row = db.execute(
                    select(TaxPolicySigningKey).where(
                        TaxPolicySigningKey.business_id == business_id,
                        TaxPolicySigningKey.key_id == cand.key_id,
                    )
                ).scalar_one_or_none()
                if not key_row or key_row.status != "ACTIVE":
                    continue
            return cand
        return None

    # ------------------------------------------------------------------
    # OD-001: SIGNED JSON TAX POLICY PACKAGES & TRUSTED KEY REGISTRY
    # ------------------------------------------------------------------

    @classmethod
    def register_signing_key(
        cls,
        db: Session,
        business_id: str,
        key_id: str,
        public_key_pem: str,
        actor_id: str,
    ) -> TaxPolicySigningKey:
        clean_id = key_id.strip()
        if not clean_id:
            raise TaxAndFxError("key_id is required.")
        try:
            loaded = serialization.load_pem_public_key(public_key_pem.strip().encode("utf-8"))
        except Exception as exc:
            raise TaxAndFxError(f"Invalid Ed25519 public key PEM: {exc}") from exc
        if not isinstance(loaded, ed25519.Ed25519PublicKey):
            raise TaxAndFxError("Public key must be an Ed25519 key.")

        existing = db.execute(
            select(TaxPolicySigningKey).where(
                TaxPolicySigningKey.business_id == business_id,
                TaxPolicySigningKey.key_id == clean_id,
            )
        ).scalar_one_or_none()
        if existing:
            raise TaxAndFxError(f"Signing key '{clean_id}' already exists for this business.")

        key_row = TaxPolicySigningKey(
            business_id=business_id,
            key_id=clean_id,
            algorithm="ed25519",
            public_key_pem=public_key_pem.strip(),
            status="ACTIVE",
            created_by=actor_id,
        )
        db.add(key_row)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role="owner",
            event_category="TAX_SIGNING_KEY_REGISTERED",
            target_entity="TaxPolicySigningKey",
            target_id=key_row.id,
            change_summary={"key_id": clean_id, "algorithm": "ed25519"},
            rationale=f"Registered trusted Ed25519 tax signing key {clean_id}",
        )
        return key_row

    @classmethod
    def list_signing_keys(cls, db: Session, business_id: str) -> list[TaxPolicySigningKey]:
        return list(
            db.execute(
                select(TaxPolicySigningKey)
                .where(TaxPolicySigningKey.business_id == business_id)
                .order_by(TaxPolicySigningKey.created_at.desc())
            )
            .scalars()
            .all()
        )

    @classmethod
    def revoke_signing_key(
        cls,
        db: Session,
        business_id: str,
        key_id: str,
        actor_id: str,
        reason: str,
    ) -> TaxPolicySigningKey:
        key_row = db.execute(
            select(TaxPolicySigningKey).where(
                TaxPolicySigningKey.business_id == business_id,
                TaxPolicySigningKey.key_id == key_id.strip(),
            )
        ).scalar_one_or_none()
        if not key_row:
            raise TaxAndFxError(f"Signing key '{key_id}' not found.")
        if key_row.status == "REVOKED":
            raise TaxAndFxError(f"Signing key '{key_id}' is already revoked.")
        key_row.status = "REVOKED"
        key_row.revoked_at = datetime.now(UTC)
        key_row.revoked_by = actor_id
        key_row.revocation_reason = reason.strip() or "Key rotated/revoked"
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role="owner",
            event_category="TAX_SIGNING_KEY_REVOKED",
            target_entity="TaxPolicySigningKey",
            target_id=key_row.id,
            change_summary={"key_id": key_row.key_id, "reason": key_row.revocation_reason},
            rationale=key_row.revocation_reason,
        )
        return key_row

    @classmethod
    def import_signed_tax_policy_package(
        cls,
        db: Session,
        business_id: str,
        package_payload: dict[str, Any],
        signature_hex: str,
        key_id: str,
        actor_id: str,
    ) -> TaxPolicy:
        """Verify Ed25519 signature & schema of a JSON tax policy package and import as INACTIVE (never auto-activated)."""
        key_row = db.execute(
            select(TaxPolicySigningKey).where(
                TaxPolicySigningKey.business_id == business_id,
                TaxPolicySigningKey.key_id == key_id.strip(),
            )
        ).scalar_one_or_none()
        if not key_row:
            raise TaxAndFxError(f"Untrusted signing key '{key_id}'.")
        if key_row.status != "ACTIVE":
            raise TaxAndFxError(f"Signing key '{key_id}' is REVOKED.")

        canonical_bytes = json.dumps(package_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        pkg_hash = hashlib.sha256(canonical_bytes).hexdigest()
        try:
            sig_bytes = bytes.fromhex(signature_hex.strip())
            pub_key = serialization.load_pem_public_key(key_row.public_key_pem.encode("utf-8"))
            if not isinstance(pub_key, ed25519.Ed25519PublicKey):
                raise TaxAndFxError("Stored key is not Ed25519.")
            pub_key.verify(sig_bytes, canonical_bytes)
        except (ValueError, InvalidSignature) as exc:
            raise TaxAndFxError("Signed tax policy package failed Ed25519 signature verification.") from exc

        required = ("policy_code", "jurisdiction", "tax_type", "name", "rate", "effective_from")
        missing = [f for f in required if f not in package_payload or package_payload[f] in (None, "")]
        if missing:
            raise TaxAndFxError(f"Tax policy package missing required fields: {missing}")

        jur = str(package_payload["jurisdiction"]).strip().upper()
        if not re.fullmatch(r"[A-Z]{2,3}", jur):
            raise TaxAndFxError(f"Invalid ISO 3166 jurisdiction code '{jur}'.")

        eff_from = date.fromisoformat(str(package_payload["effective_from"]))
        eff_to = date.fromisoformat(str(package_payload["effective_to"])) if package_payload.get("effective_to") else None
        policy = cls.create_tax_policy(
            db=db,
            business_id=business_id,
            policy_code=str(package_payload["policy_code"]),
            jurisdiction=jur,
            tax_type=str(package_payload["tax_type"]),
            name=str(package_payload["name"]),
            rate=Decimal(str(package_payload["rate"])),
            effective_from=eff_from,
            effective_to=eff_to,
            is_inclusive=bool(package_payload.get("is_inclusive", False)),
            is_exempt=bool(package_payload.get("is_exempt", False)),
            output_tax_account_code=str(package_payload.get("output_tax_account_code", "2210")),
            input_tax_account_code=str(package_payload.get("input_tax_account_code", "2220")),
            evidence_reference=str(package_payload.get("evidence_reference") or ""),
            created_by=actor_id,
        )
        policy.is_active = False  # OD-001: never auto-activated on import
        policy.gazette_reference = str(package_payload.get("gazette_reference") or "")
        policy.signature_hex = signature_hex.strip()
        policy.key_id = key_row.key_id
        policy.package_hash = pkg_hash
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role="operator",
            event_category="TAX_POLICY_PACKAGE_IMPORTED",
            target_entity="TaxPolicy",
            target_id=policy.id,
            change_summary={"key_id": key_row.key_id, "package_hash": pkg_hash, "is_active": False},
            rationale=f"Imported signed tax package {policy.policy_code} v{policy.version} (inactive pending approval)",
        )
        return policy

    @classmethod
    def activate_tax_policy(
        cls,
        db: Session,
        business_id: str,
        policy_id: str,
        approver_id: str,
        actor_role: str,
    ) -> TaxPolicy:
        policy = db.get(TaxPolicy, policy_id)
        if not policy or policy.business_id != business_id:
            raise TaxAndFxError("Tax policy not found.")
        if policy.key_id:
            key_row = db.execute(
                select(TaxPolicySigningKey).where(
                    TaxPolicySigningKey.business_id == business_id,
                    TaxPolicySigningKey.key_id == policy.key_id,
                )
            ).scalar_one_or_none()
            if not key_row or key_row.status != "ACTIVE":
                raise TaxAndFxError("Cannot activate tax policy: signing key is missing or REVOKED.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approver_id,
            actor_role=actor_role,
            record_created_by=policy.created_by,
            record_description=f"TaxPolicy {policy.policy_code} v{policy.version}",
            target_entity="TaxPolicy",
            target_id=policy.id,
        )
        policy.is_active = True
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=approver_id,
            actor_role=actor_role,
            event_category="TAX_POLICY_ACTIVATED",
            target_entity="TaxPolicy",
            target_id=policy.id,
            change_summary={"policy_code": policy.policy_code, "version": policy.version, "is_active": True},
            rationale=f"Activated tax policy {policy.policy_code} v{policy.version}",
        )
        return policy

    @classmethod
    def rollback_tax_policy(
        cls,
        db: Session,
        business_id: str,
        policy_id: str,
        actor_id: str,
        actor_role: str,
        reason: str,
    ) -> TaxPolicy:
        policy = db.get(TaxPolicy, policy_id)
        if not policy or policy.business_id != business_id:
            raise TaxAndFxError("Tax policy not found.")
        policy.is_active = False
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="TAX_POLICY_ROLLED_BACK",
            target_entity="TaxPolicy",
            target_id=policy.id,
            change_summary={"policy_code": policy.policy_code, "version": policy.version, "is_active": False},
            rationale=reason.strip() or f"Rolled back tax policy {policy.policy_code} v{policy.version}",
        )
        return policy

    @classmethod
    def calculate_tax(
        cls,
        db: Session,
        business_id: str,
        amount: Decimal,
        jurisdiction: str,
        tax_type: str,
        as_of_date: date,
        direction: str = "OUTPUT",
    ) -> dict[str, Any]:
        """Compute tax using explicit policy only; returns UNAVAILABLE when policy missing."""
        amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
        if amt < Decimal("0.0000"):
            raise TaxAndFxError("Taxable amount cannot be negative.")

        policy = cls.resolve_applicable_policy(db, business_id, jurisdiction, tax_type, as_of_date)
        if not policy:
            return {
                "status": "UNAVAILABLE",
                "warning": (
                    f"No active tax policy configured for jurisdiction '{jurisdiction.upper()}', "
                    f"tax_type '{tax_type.upper()}' on {as_of_date.isoformat()}."
                ),
                "policy_id": None,
                "policy_code": None,
                "version": None,
                "subtotal": None,
                "tax_amount": None,
                "total_amount": None,
                "tax_account_code": None,
            }

        rate = Decimal(str(policy.rate))
        if policy.is_exempt or rate == Decimal(0):
            subtotal = amt
            tax_amt = Decimal("0.0000")
            total = amt
        elif policy.is_inclusive:
            subtotal = (amt / (Decimal(1) + rate)).quantize(Decimal("0.0001"))
            tax_amt = (amt - subtotal).quantize(Decimal("0.0001"))
            total = amt
        else:
            subtotal = amt
            tax_amt = (amt * rate).quantize(Decimal("0.0001"))
            total = (subtotal + tax_amt).quantize(Decimal("0.0001"))

        acct_code = (
            policy.output_tax_account_code
            if direction.strip().upper() == "OUTPUT"
            else policy.input_tax_account_code
        )
        return {
            "status": "CALCULATED",
            "warning": None,
            "policy_id": policy.id,
            "policy_code": f"{policy.policy_code}:v{policy.version}",
            "version": policy.version,
            "jurisdiction": policy.jurisdiction,
            "tax_type": policy.tax_type,
            "rate": str(rate),
            "is_inclusive": policy.is_inclusive,
            "is_exempt": policy.is_exempt,
            "subtotal": str(subtotal),
            "tax_amount": str(tax_amt),
            "total_amount": str(total),
            "tax_account_code": acct_code,
            "evidence_reference": policy.evidence_reference,
        }

    # ------------------------------------------------------------------
    # FX EXCHANGE RATES & PERIOD-END REVALUATION
    # ------------------------------------------------------------------

    @classmethod
    def record_exchange_rate(
        cls,
        db: Session,
        business_id: str,
        from_currency: str,
        to_currency: str,
        rate: Decimal,
        effective_date: date,
        source: str,
        source_reference: str | None = None,
        created_by: str | None = None,
    ) -> FxExchangeRate:
        src_c = from_currency.strip().upper()
        dst_c = to_currency.strip().upper()
        if len(src_c) != 3 or len(dst_c) != 3:
            raise TaxAndFxError("Currencies must be 3-letter ISO codes.")
        if src_c == dst_c:
            raise TaxAndFxError("from_currency and to_currency must differ.")
        dec_rate = Decimal(str(rate)).quantize(Decimal("0.00000001"))
        if dec_rate <= Decimal(0):
            raise TaxAndFxError("FX exchange rate must be strictly positive.")
        if not source or not source.strip():
            raise TaxAndFxError("FX rate source attribution is required.")
        clean_source = source.strip()

        existing = db.execute(
            select(FxExchangeRate).where(
                FxExchangeRate.business_id == business_id,
                FxExchangeRate.from_currency == src_c,
                FxExchangeRate.to_currency == dst_c,
                FxExchangeRate.effective_date == effective_date,
                FxExchangeRate.source == clean_source,
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise TaxAndFxConflictError(
                f"FX exchange rate already exists for {src_c}/{dst_c} on {effective_date.isoformat()} from source '{clean_source}'."
            )

        fx = FxExchangeRate(
            business_id=business_id,
            from_currency=src_c,
            to_currency=dst_c,
            rate=dec_rate,
            effective_date=effective_date,
            source=clean_source,
            source_reference=source_reference,
            created_by=created_by,
        )
        try:
            with db.begin_nested():
                db.add(fx)
                db.flush()
        except IntegrityError as exc:
            err_msg = str(getattr(exc, "orig", exc))
            if (
                "uq_fx_rate_biz_pair_date_source" in err_msg
                or "UNIQUE constraint failed: finance_fx_rates." in err_msg
            ):
                raise TaxAndFxConflictError(
                    f"FX exchange rate already exists for {src_c}/{dst_c} on {effective_date.isoformat()} from source '{clean_source}'."
                ) from exc
            raise
        return fx

    @classmethod
    def list_exchange_rates(cls, db: Session, business_id: str) -> list[FxExchangeRate]:
        return list(
            db.execute(
                select(FxExchangeRate)
                .where(FxExchangeRate.business_id == business_id)
                .order_by(FxExchangeRate.effective_date.desc(), FxExchangeRate.from_currency)
            )
            .scalars()
            .all()
        )

    @classmethod
    def get_exchange_rate(
        cls,
        db: Session,
        business_id: str,
        from_currency: str,
        to_currency: str,
        as_of_date: date,
    ) -> FxExchangeRate | None:
        """Lookup most recent explicit FX rate on or before as_of_date (returns None if missing)."""
        return (
            db.execute(
                select(FxExchangeRate)
                .where(
                    FxExchangeRate.business_id == business_id,
                    FxExchangeRate.from_currency == from_currency.strip().upper(),
                    FxExchangeRate.to_currency == to_currency.strip().upper(),
                    FxExchangeRate.effective_date <= as_of_date,
                )
                .order_by(FxExchangeRate.effective_date.desc(), FxExchangeRate.created_at.desc())
            )
            .scalars()
            .first()
        )

    @classmethod
    def create_revaluation_draft(
        cls,
        db: Session,
        business_id: str,
        period_id: str,
        revaluation_date: date,
        created_by: str,
    ) -> FxRevaluationRun:
        """Compute period-end unrealized FX gain/loss on open foreign monetary balances in DRAFT."""
        biz = db.get(Business, business_id)
        if not biz:
            raise TaxAndFxError("Business not found.")
        func_curr = (biz.currency or "AED").upper()

        period = db.get(AccountingPeriod, period_id)
        if not period or period.business_id != business_id:
            raise TaxAndFxError("Accounting period not found.")
        if period.is_closed:
            raise TaxAndFxError(f"Period '{period.period_code}' is closed.")

        exposures: list[dict[str, Any]] = []
        total_unrealized = Decimal("0.0000")

        # 1. Foreign currency bank balances (from statement transactions)
        fc_banks = list(
            db.execute(
                select(FinanceBankAccount).where(
                    FinanceBankAccount.business_id == business_id,
                    FinanceBankAccount.currency != func_curr,
                    FinanceBankAccount.is_active.is_(True),
                )
            )
            .scalars()
            .all()
        )
        for bank in fc_banks:
            txns = list(
                db.execute(
                    select(BankStatementTransaction).where(
                        BankStatementTransaction.business_id == business_id,
                        BankStatementTransaction.bank_account_id == bank.id,
                        BankStatementTransaction.transaction_date <= revaluation_date,
                    )
                )
                .scalars()
                .all()
            )
            if not txns:
                continue
            fc_bal = sum((t.amount for t in txns), Decimal("0.0000"))
            if fc_bal == Decimal("0.0000"):
                continue
            hist_date = max(t.transaction_date for t in txns)
            hist_rate = cls.get_exchange_rate(db, business_id, bank.currency, func_curr, hist_date)
            close_rate = cls.get_exchange_rate(db, business_id, bank.currency, func_curr, revaluation_date)
            if not hist_rate or not close_rate:
                raise TaxAndFxError(
                    f"Missing explicit FX rate for {bank.currency}->{func_curr} "
                    f"(required dates: {hist_date.isoformat()} and {revaluation_date.isoformat()})."
                )
            delta = (fc_bal * (Decimal(str(close_rate.rate)) - Decimal(str(hist_rate.rate)))).quantize(Decimal("0.0001"))
            total_unrealized += delta
            exposures.append({
                "exposure_type": "BANK_ACCOUNT",
                "source_id": bank.id,
                "gl_account_id": bank.gl_account_id,
                "currency": bank.currency,
                "foreign_amount": str(fc_bal),
                "historical_rate": str(hist_rate.rate),
                "historical_rate_id": hist_rate.id,
                "closing_rate": str(close_rate.rate),
                "closing_rate_id": close_rate.id,
                "unrealized_gain_loss": str(delta),
            })

        # 2. Foreign AR Invoices (ISSUED / PARTIALLY_PAID / OVERDUE)
        ar_acct = ChartOfAccountsService.get_account_by_code(db, business_id, "1100")
        fc_invoices = list(
            db.execute(
                select(Invoice).where(
                    Invoice.business_id == business_id,
                    Invoice.currency != func_curr,
                    Invoice.status.in_([
                        InvoiceStatus.ISSUED.value,
                        InvoiceStatus.PARTIALLY_PAID.value,
                        InvoiceStatus.OVERDUE.value,
                    ]),
                    Invoice.invoice_date <= revaluation_date,
                    Invoice.balance_due > Decimal("0.0000"),
                )
            )
            .scalars()
            .all()
        )
        for inv in fc_invoices:
            hist_rate = cls.get_exchange_rate(db, business_id, inv.currency, func_curr, inv.invoice_date)
            close_rate = cls.get_exchange_rate(db, business_id, inv.currency, func_curr, revaluation_date)
            if not hist_rate or not close_rate:
                raise TaxAndFxError(
                    f"Missing explicit FX rate for AR Invoice {inv.invoice_number} ({inv.currency}->{func_curr})."
                )
            delta = (inv.balance_due * (Decimal(str(close_rate.rate)) - Decimal(str(hist_rate.rate)))).quantize(Decimal("0.0001"))
            total_unrealized += delta
            exposures.append({
                "exposure_type": "AR_INVOICE",
                "source_id": inv.id,
                "gl_account_id": ar_acct.id if ar_acct else None,
                "currency": inv.currency,
                "foreign_amount": str(inv.balance_due),
                "historical_rate": str(hist_rate.rate),
                "historical_rate_id": hist_rate.id,
                "closing_rate": str(close_rate.rate),
                "closing_rate_id": close_rate.id,
                "unrealized_gain_loss": str(delta),
            })

        # 3. Foreign AP Vendor Bills (APPROVED / PARTIALLY_PAID) -> liability: rate increase is FX loss
        ap_acct = ChartOfAccountsService.get_account_by_code(db, business_id, "2010")
        fc_bills = list(
            db.execute(
                select(VendorBill).where(
                    VendorBill.business_id == business_id,
                    VendorBill.currency != func_curr,
                    VendorBill.status.in_([BillStatus.APPROVED.value, BillStatus.PARTIALLY_PAID.value]),
                    VendorBill.bill_date <= revaluation_date,
                    VendorBill.balance_due > Decimal("0.0000"),
                )
            )
            .scalars()
            .all()
        )
        for bill in fc_bills:
            hist_rate = cls.get_exchange_rate(db, business_id, bill.currency, func_curr, bill.bill_date)
            close_rate = cls.get_exchange_rate(db, business_id, bill.currency, func_curr, revaluation_date)
            if not hist_rate or not close_rate:
                raise TaxAndFxError(
                    f"Missing explicit FX rate for AP Bill {bill.bill_number} ({bill.currency}->{func_curr})."
                )
            delta = (Decimal(-1) * bill.balance_due * (Decimal(str(close_rate.rate)) - Decimal(str(hist_rate.rate)))).quantize(Decimal("0.0001"))
            total_unrealized += delta
            exposures.append({
                "exposure_type": "AP_BILL",
                "source_id": bill.id,
                "gl_account_id": ap_acct.id if ap_acct else None,
                "currency": bill.currency,
                "foreign_amount": str(bill.balance_due),
                "historical_rate": str(hist_rate.rate),
                "historical_rate_id": hist_rate.id,
                "closing_rate": str(close_rate.rate),
                "closing_rate_id": close_rate.id,
                "unrealized_gain_loss": str(delta),
            })

        run = FxRevaluationRun(
            business_id=business_id,
            period_id=period.id,
            revaluation_date=revaluation_date,
            functional_currency=func_curr,
            status="DRAFT",
            unrealized_gain_loss=total_unrealized.quantize(Decimal("0.0001")),
            details_json={"exposures": exposures},
            created_by=created_by,
        )
        db.add(run)
        db.flush()
        return run

    @classmethod
    def compute_realized_fx_gain_loss(
        cls,
        foreign_amount: Decimal,
        booking_rate: Decimal,
        settlement_rate: Decimal,
        is_receivable: bool = True,
    ) -> Decimal:
        """Compute realized FX gain (+) or loss (-) on AR/AP settlement in functional currency."""
        amt = Decimal(str(foreign_amount))
        booked = (amt * Decimal(str(booking_rate))).quantize(Decimal("0.0001"))
        settled = (amt * Decimal(str(settlement_rate))).quantize(Decimal("0.0001"))
        return (settled - booked) if is_receivable else (booked - settled)

    @classmethod
    def build_settlement_fx_lines(
        cls,
        db: Session,
        business_id: str,
        doc_currency: str,
        doc_date: date,
        settlement_date: date,
        foreign_amount: Decimal,
        bank_account_id: str,
        subledger_account_id: str,
        is_receivable: bool,
        description_prefix: str,
    ) -> tuple[str, list[dict[str, Any]], Decimal]:
        """Build balanced GL lines in functional currency for AR/AP settlement, including realized FX gain/loss."""
        amt = Decimal(str(foreign_amount)).quantize(Decimal("0.0001"))
        biz = db.get(Business, business_id)
        func_curr = (biz.currency if biz and biz.currency else doc_currency).upper()
        doc_curr = (doc_currency or func_curr).upper()

        if doc_curr == func_curr:
            if is_receivable:
                lines = [
                    {"account_id": bank_account_id, "debit_amount": amt, "credit_amount": Decimal("0.0000"), "description": f"{description_prefix} receipt"},
                    {"account_id": subledger_account_id, "debit_amount": Decimal("0.0000"), "credit_amount": amt, "description": f"{description_prefix} AR settlement"},
                ]
            else:
                lines = [
                    {"account_id": subledger_account_id, "debit_amount": amt, "credit_amount": Decimal("0.0000"), "description": f"{description_prefix} AP settlement"},
                    {"account_id": bank_account_id, "debit_amount": Decimal("0.0000"), "credit_amount": amt, "description": f"{description_prefix} disbursement"},
                ]
            return func_curr, lines, Decimal("0.0000")

        book_rate_row = cls.get_exchange_rate(db, business_id, doc_curr, func_curr, doc_date)
        settle_rate_row = cls.get_exchange_rate(db, business_id, doc_curr, func_curr, settlement_date)
        if not book_rate_row or not settle_rate_row:
            raise TaxAndFxError(
                f"Missing explicit FX rate for {doc_curr}->{func_curr} on {doc_date.isoformat()} or {settlement_date.isoformat()}."
            )

        book_rate = Decimal(str(book_rate_row.rate))
        settle_rate = Decimal(str(settle_rate_row.rate))
        booked_func = (amt * book_rate).quantize(Decimal("0.0001"))
        settled_func = (amt * settle_rate).quantize(Decimal("0.0001"))
        realized_gl = cls.compute_realized_fx_gain_loss(amt, book_rate, settle_rate, is_receivable=is_receivable)

        lines: list[dict[str, Any]] = []
        if is_receivable:
            lines.append({"account_id": bank_account_id, "debit_amount": settled_func, "credit_amount": Decimal("0.0000"), "description": f"{description_prefix} receipt ({doc_curr}@{settle_rate})"})
            lines.append({"account_id": subledger_account_id, "debit_amount": Decimal("0.0000"), "credit_amount": booked_func, "description": f"{description_prefix} AR settlement ({doc_curr}@{book_rate})"})
        else:
            lines.append({"account_id": subledger_account_id, "debit_amount": booked_func, "credit_amount": Decimal("0.0000"), "description": f"{description_prefix} AP settlement ({doc_curr}@{book_rate})"})
            lines.append({"account_id": bank_account_id, "debit_amount": Decimal("0.0000"), "credit_amount": settled_func, "description": f"{description_prefix} disbursement ({doc_curr}@{settle_rate})"})

        if realized_gl != Decimal("0.0000"):
            fx_acct = ChartOfAccountsService.get_account_by_code(db, business_id, "8100")
            if not fx_acct:
                raise TaxAndFxError("COA account 8100 (FX Gain/Loss) not found for realized FX settlement.")
            if realized_gl > Decimal("0.0000"):
                lines.append({"account_id": fx_acct.id, "debit_amount": Decimal("0.0000"), "credit_amount": realized_gl, "description": f"Realized FX gain ({doc_curr}->{func_curr})"})
            else:
                lines.append({"account_id": fx_acct.id, "debit_amount": abs(realized_gl), "credit_amount": Decimal("0.0000"), "description": f"Realized FX loss ({doc_curr}->{func_curr})"})

        return func_curr, lines, realized_gl

    @classmethod
    def approve_and_post_revaluation(
        cls,
        db: Session,
        business_id: str,
        run_id: str,
        approver_id: str,
        actor_role: str,
        allow_emergency_override: bool = False,
        emergency_reason: str | None = None,
        auto_reverse_t_plus_1: bool = True,
    ) -> FxRevaluationRun:
        """Approve and post period-end unrealized FX revaluation journal under Maker/Checker controls."""
        run = db.get(FxRevaluationRun, run_id)
        if not run or run.business_id != business_id:
            raise TaxAndFxError("FX revaluation run not found.")
        if run.status == "POSTED" or run.journal_entry_id:
            raise TaxAndFxError("FX revaluation run has already been posted.")
        if run.status != "DRAFT":
            raise TaxAndFxError(f"FX revaluation run must be DRAFT (current: {run.status}).")

        is_self = MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approver_id,
            actor_role=actor_role,
            record_created_by=run.created_by,
            record_description=f"FxRevaluationRun {run.id}",
            target_entity="FxRevaluationRun",
            target_id=run.id,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        fx_gain_loss_acct: Account | None = ChartOfAccountsService.get_account_by_code(db, business_id, "8100")
        if not fx_gain_loss_acct:
            raise TaxAndFxError("COA account 8100 (Unrealized FX Gain/Loss) not found.")

        exposures = run.details_json.get("exposures", []) if run.details_json else []
        acct_deltas: dict[str, Decimal] = {}
        for exp in exposures:
            gl_id = exp.get("gl_account_id")
            delta = Decimal(str(exp.get("unrealized_gain_loss", "0"))).quantize(Decimal("0.0001"))
            if gl_id and delta != Decimal("0.0000"):
                acct_deltas[gl_id] = acct_deltas.get(gl_id, Decimal("0.0000")) + delta

        je_id: str | None = None
        net_delta = sum(acct_deltas.values(), Decimal("0.0000")).quantize(Decimal("0.0001"))
        if net_delta != Decimal("0.0000"):
            je_lines: list[dict[str, Any]] = []
            for gl_id, d_val in acct_deltas.items():
                if d_val > Decimal("0.0000"):
                    je_lines.append({"account_id": gl_id, "debit_amount": d_val, "credit_amount": Decimal("0.0000"), "description": "FX revaluation gain adjustment"})
                elif d_val < Decimal("0.0000"):
                    je_lines.append({"account_id": gl_id, "debit_amount": Decimal("0.0000"), "credit_amount": abs(d_val), "description": "FX revaluation loss adjustment"})

            if net_delta > Decimal("0.0000"):
                je_lines.append({"account_id": fx_gain_loss_acct.id, "debit_amount": Decimal("0.0000"), "credit_amount": net_delta, "description": "Unrealized FX gain"})
            else:
                je_lines.append({"account_id": fx_gain_loss_acct.id, "debit_amount": abs(net_delta), "credit_amount": Decimal("0.0000"), "description": "Unrealized FX loss"})

            je = LedgerService.create_journal_entry(
                db=db,
                business_id=business_id,
                entry_date=run.revaluation_date,
                accounting_date=run.revaluation_date,
                description=f"Period-End FX Revaluation ({run.revaluation_date.isoformat()})",
                lines=je_lines,
                source_type=JournalSourceType.FX_REVALUATION.value,
                source_id=f"fx_reval_{run.id}",
                currency=run.functional_currency,
                created_by=run.created_by,
            )
            posted = LedgerService.post_entry(
                db=db,
                business_id=business_id,
                entry_id=je.id,
                posted_by=approver_id,
                actor_role=actor_role,
                rationale=f"Approved Period-End FX Revaluation {run.id}",
                allow_emergency_override=allow_emergency_override,
                emergency_reason=emergency_reason,
                is_system_origin=False,
            )
            je_id = posted.id
            rev_je_id: str | None = None
            rev_date: date | None = None
            if auto_reverse_t_plus_1:
                rev_date = run.revaluation_date + timedelta(days=1)
                PeriodService.get_or_create_monthly_period(db, business_id, rev_date)
                _, rev_je = LedgerService.reverse_entry(
                    db=db,
                    business_id=business_id,
                    entry_id=posted.id,
                    reversal_date=rev_date,
                    reason=f"OD-002 T+1 Auto-Reversal for FX Revaluation {run.id}",
                    reversed_by=approver_id,
                    actor_role=actor_role,
                )
                rev_je_id = rev_je.id
        else:
            rev_je_id = None
            rev_date = None

        run.status = "POSTED"
        run.approved_by = approver_id
        run.approved_at = datetime.now(UTC)
        run.is_self_approved = is_self
        run.journal_entry_id = je_id
        run.reversal_date = rev_date
        run.reversal_journal_entry_id = rev_je_id
        db.flush()
        return run

    @classmethod
    def list_revaluation_runs(cls, db: Session, business_id: str) -> list[FxRevaluationRun]:
        return list(
            db.execute(
                select(FxRevaluationRun)
                .where(FxRevaluationRun.business_id == business_id)
                .order_by(FxRevaluationRun.revaluation_date.desc(), FxRevaluationRun.created_at.desc())
            )
            .scalars()
            .all()
        )
