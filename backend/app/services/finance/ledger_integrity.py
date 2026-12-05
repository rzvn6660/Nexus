"""Cryptographic Ledger Integrity, HMAC-SHA256 Signing & External Checkpoint Engine (R1).

Provides:
- RFC 8785 V2 canonical hash computation for JournalEntry (with V1 legacy support).
- HMAC-SHA256 signing and constant-time verification via SigningKeyManager.
- Append-only external signed head-hash checkpointing for tail-truncation detection.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.canonical_json import canonical_json_dumps, canonical_sha256, normalize_timestamp_utc
from app.core.signing_key_manager import SigningKeyError, SigningKeyManager
from app.models.finance.journal import JournalEntry, JournalEntryStatus
from app.models.tenant import Business

logger = logging.getLogger(__name__)

_DEFAULT_DEV_LEDGER_SECRET = "nexus_dev_only_ephemeral_ledger_hmac_key_256bit_seed_v1"
DEFAULT_CHECKPOINT_PATH = Path(__file__).resolve().parents[3] / "reports" / "ledger_checkpoints.jsonl"


def _is_production_env() -> bool:
    env = (os.getenv("APP_ENV") or os.getenv("ENVIRONMENT") or "").strip().lower()
    return env in ("production", "prod")


def resolve_ledger_signing_key(db: Session, business_id: str, key_version: int = 1) -> tuple[bytes, str]:
    """Derive tenant-isolated 256-bit HMAC-SHA256 key and key_id via SigningKeyManager."""
    org_id = (
        db.execute(select(Business.organization_id).where(Business.id == business_id)).scalar_one_or_none()
        or "default_org"
    )
    key_id = SigningKeyManager.get_key_id(business_id, key_version=key_version)
    try:
        key_bytes = SigningKeyManager.derive_tenant_signing_key(
            business_id=business_id,
            organization_id=org_id,
            key_version=key_version,
        )
        return key_bytes, key_id
    except SigningKeyError:
        if _is_production_env():
            raise
        key_bytes = SigningKeyManager.derive_tenant_signing_key(
            business_id=business_id,
            organization_id=org_id,
            key_version=key_version,
            raw_secret=_DEFAULT_DEV_LEDGER_SECRET,
        )
        return key_bytes, key_id


def compute_journal_hash_v1(entry: JournalEntry, prev_hash: str | None) -> str:
    """Legacy V1 hash calculation matching pre-037 posted entries."""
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


def compute_journal_hash_v2(
    entry: JournalEntry,
    prev_hash: str,
    chain_sequence: int,
) -> str:
    """R1 V2 RFC 8785 canonical SHA-256 hash covering identity, metadata, amounts, and lines."""
    if entry.posted_at is None:
        raise ValueError("posted_at must be assigned before computing V2 canonical journal hash.")
    payload: dict[str, Any] = {
        "schema_version": 2,
        "id": entry.id,
        "business_id": entry.business_id,
        "chain_sequence": chain_sequence,
        "entry_number": entry.entry_number,
        "entry_date": entry.entry_date.isoformat(),
        "accounting_date": entry.accounting_date.isoformat(),
        "period_id": entry.period_id or "",
        "currency": entry.currency,
        "source_type": entry.source_type,
        "source_id": entry.source_id or "",
        "reversal_of_id": entry.reversal_of_id or "",
        "description": entry.description,
        "memo": entry.memo or "",
        "total_debit": f"{entry.total_debit:.4f}",
        "total_credit": f"{entry.total_credit:.4f}",
        "created_by": entry.created_by or "",
        "posted_by": entry.posted_by or "",
        "posted_at": normalize_timestamp_utc(entry.posted_at),
        "is_self_approved": bool(entry.is_self_approved),
        "prev_hash": prev_hash,
        "lines": [
            {
                "line_number": line.line_number,
                "account_id": line.account_id,
                "debit_amount": f"{line.debit_amount:.4f}",
                "credit_amount": f"{line.credit_amount:.4f}",
                "description": line.description or "",
                "memo": line.memo or "",
            }
            for line in sorted(entry.lines, key=lambda l: l.line_number)
        ],
    }
    return canonical_sha256(payload)


def sign_entry_hash(db: Session, business_id: str, entry_hash: str) -> tuple[str, str, str]:
    """Return (signature_hex, signature_key_id, signature_algorithm) for entry_hash."""
    key_bytes, key_id = resolve_ledger_signing_key(db, business_id)
    sig_hex = SigningKeyManager.sign_digest(key_bytes, entry_hash)
    return sig_hex, key_id, "hmac-sha256"


def verify_entry_signature(
    db: Session,
    business_id: str,
    entry_hash: str,
    signature_hex: str,
    key_id: str | None = None,
) -> bool:
    """Verify HMAC-SHA256 signature over entry_hash in constant time."""
    key_version = 1
    if key_id and key_id.startswith("k_v"):
        try:
            key_version = int(key_id.split("_")[1][1:])
        except (IndexError, ValueError):
            key_version = 1
    key_bytes, _ = resolve_ledger_signing_key(db, business_id, key_version=key_version)
    return hmac.compare_digest(SigningKeyManager.sign_digest(key_bytes, entry_hash), signature_hex)


def write_ledger_checkpoint(
    db: Session,
    business_id: str,
    last_sequence: int,
    head_hash: str,
    checkpoint_path: Path | None = None,
) -> dict[str, Any]:
    """Append a signed head-hash checkpoint outside PostgreSQL to detect tail truncation."""
    target = checkpoint_path or Path(os.getenv("NEXUS_LEDGER_CHECKPOINT_FILE") or DEFAULT_CHECKPOINT_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    ts = normalize_timestamp_utc(datetime.now(UTC))
    body = {
        "business_id": business_id,
        "last_sequence": last_sequence,
        "head_hash": head_hash,
        "timestamp": ts,
    }
    digest = canonical_sha256(body)
    key_bytes, key_id = resolve_ledger_signing_key(db, business_id)
    record = {
        **body,
        "key_id": key_id,
        "signature_algorithm": "hmac-sha256",
        "signature_hex": SigningKeyManager.sign_digest(key_bytes, digest),
    }
    with target.open("a", encoding="utf-8") as fh:
        fh.write(canonical_json_dumps(record) + "\n")
    return record


def verify_business_ledger_chain(db: Session, business_id: str) -> dict[str, Any]:
    """Verify V1/V2 hash chain, monotonic link integrity, and HMAC signatures for a tenant."""
    posted_entries = list(
        db.execute(
            select(JournalEntry)
            .where(
                JournalEntry.business_id == business_id,
                JournalEntry.status.in_(
                    [JournalEntryStatus.POSTED.value, JournalEntryStatus.REVERSED.value]
                ),
            )
            .order_by(
                JournalEntry.chain_sequence.asc().nullslast(),
                JournalEntry.posted_at.asc(),
                JournalEntry.id.asc(),
            )
        )
        .scalars()
        .all()
    )
    if not posted_entries:
        return {
            "status": "EMPTY",
            "posted_entries_count": 0,
            "posted_entries": [],
            "last_sequence": None,
            "head_hash": None,
            "errors": [],
        }

    crypto_errors: list[str] = []
    prev_hash_expected = "GENESIS"
    last_seq: int | None = None
    head_hash: str | None = None
    for je in posted_entries:
        stored_prev = je.prev_hash or "GENESIS"
        if stored_prev != prev_hash_expected:
            crypto_errors.append(f"{je.entry_number} prev_hash mismatch")
        if je.hash_version == 2 and je.chain_sequence is not None and je.posted_at is not None:
            recalc = compute_journal_hash_v2(je, stored_prev, je.chain_sequence)
        else:
            recalc = compute_journal_hash_v1(je, stored_prev)
        if je.entry_hash != recalc:
            crypto_errors.append(f"{je.entry_number} hash mismatch")
        if je.signature_hex and not verify_entry_signature(
            db, business_id, je.entry_hash or "", je.signature_hex, je.signature_key_id
        ):
            crypto_errors.append(f"{je.entry_number} signature invalid")
        prev_hash_expected = je.entry_hash or prev_hash_expected
        last_seq = je.chain_sequence
        head_hash = je.entry_hash

    return {
        "status": "TAMPERED" if crypto_errors else "VALID",
        "posted_entries_count": len(posted_entries),
        "posted_entries": posted_entries,
        "last_sequence": last_seq,
        "head_hash": head_hash,
        "errors": crypto_errors,
    }
