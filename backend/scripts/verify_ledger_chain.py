"""Clean-Room Independent Ledger Chain Verification CLI (R1D).

Verifies General Ledger cryptographic integrity without importing LedgerService
posting methods. Supports:
- V1 (legacy pre-037) and V2 (R1 RFC 8785) canonical hash verification via hash_version.
- Gap, fork, sequence-inversion, and content-corruption detection.
- HMAC-SHA256 signature verification via SigningKeyManager.
- External signed head-hash checkpoint verification (tail-truncation detection).

Exit codes:
  0 = VALID
  2 = TAMPERING / TRUNCATION / CORRUPTION DETECTED
  1 = CLI / database connection error
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.canonical_json import canonical_sha256, normalize_timestamp_utc
from app.core.signing_key_manager import SigningKeyError, SigningKeyManager
from sqlalchemy import create_engine, text

_DEFAULT_DEV_LEDGER_SECRET = "nexus_dev_only_ephemeral_ledger_hmac_key_256bit_seed_v1"


def _is_production_env() -> bool:
    env = (os.getenv("APP_ENV") or os.getenv("ENVIRONMENT") or "").strip().lower()
    return env in ("production", "prod")


def _resolve_key(business_id: str, organization_id: str, key_id: str | None) -> bytes:
    key_version = 1
    if key_id and key_id.startswith("k_v"):
        try:
            key_version = int(key_id.split("_")[1][1:])
        except (IndexError, ValueError):
            key_version = 1
    try:
        return SigningKeyManager.derive_tenant_signing_key(
            business_id=business_id,
            organization_id=organization_id,
            key_version=key_version,
        )
    except SigningKeyError:
        if _is_production_env():
            raise
        return SigningKeyManager.derive_tenant_signing_key(
            business_id=business_id,
            organization_id=organization_id,
            key_version=key_version,
            raw_secret=_DEFAULT_DEV_LEDGER_SECRET,
        )


def _compute_v1_hash(entry: dict[str, Any], lines: list[dict[str, Any]], prev_hash: str) -> str:
    payload = {
        "business_id": entry["business_id"],
        "entry_number": entry["entry_number"],
        "accounting_date": str(entry["accounting_date"])[:10],
        "currency": entry["currency"],
        "total_debit": f"{Decimal(str(entry['total_debit'])):.4f}",
        "total_credit": f"{Decimal(str(entry['total_credit'])):.4f}",
        "prev_hash": prev_hash or "GENESIS",
        "lines": [
            {
                "line_number": ln["line_number"],
                "account_id": ln["account_id"],
                "debit_amount": f"{Decimal(str(ln['debit_amount'])):.4f}",
                "credit_amount": f"{Decimal(str(ln['credit_amount'])):.4f}",
            }
            for ln in sorted(lines, key=lambda x: x["line_number"])
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _compute_v2_hash(entry: dict[str, Any], lines: list[dict[str, Any]], prev_hash: str) -> str:
    entry_date_str = str(entry["entry_date"])[:10]
    acct_date_str = str(entry["accounting_date"])[:10]
    payload: dict[str, Any] = {
        "schema_version": 2,
        "id": entry["id"],
        "business_id": entry["business_id"],
        "chain_sequence": int(entry["chain_sequence"]),
        "entry_number": entry["entry_number"],
        "entry_date": entry_date_str,
        "accounting_date": acct_date_str,
        "period_id": entry["period_id"] or "",
        "currency": entry["currency"],
        "source_type": entry["source_type"],
        "source_id": entry["source_id"] or "",
        "reversal_of_id": entry["reversal_of_id"] or "",
        "description": entry["description"],
        "memo": entry["memo"] or "",
        "total_debit": f"{float(entry['total_debit']):.4f}"
        if not isinstance(entry["total_debit"], str) and not hasattr(entry["total_debit"], "quantize")
        else f"{entry['total_debit']:.4f}",
        "total_credit": f"{float(entry['total_credit']):.4f}"
        if not isinstance(entry["total_credit"], str) and not hasattr(entry["total_credit"], "quantize")
        else f"{entry['total_credit']:.4f}",
        "created_by": entry["created_by"] or "",
        "posted_by": entry["posted_by"] or "",
        "posted_at": normalize_timestamp_utc(entry["posted_at"]),
        "is_self_approved": bool(entry["is_self_approved"]),
        "prev_hash": prev_hash,
        "lines": [
            {
                "line_number": ln["line_number"],
                "account_id": ln["account_id"],
                "debit_amount": f"{ln['debit_amount']:.4f}"
                if hasattr(ln["debit_amount"], "quantize")
                else f"{float(ln['debit_amount']):.4f}",
                "credit_amount": f"{ln['credit_amount']:.4f}"
                if hasattr(ln["credit_amount"], "quantize")
                else f"{float(ln['credit_amount']):.4f}",
                "description": ln["description"] or "",
                "memo": ln["memo"] or "",
            }
            for ln in sorted(lines, key=lambda x: x["line_number"])
        ],
    }
    return canonical_sha256(payload)


def verify_ledger_chain(
    database_url: str,
    business_id: str,
    checkpoint_file: str | None = None,
) -> dict[str, Any]:
    """Read-only clean-room verification of a tenant's General Ledger chain."""
    engine = create_engine(database_url)
    anomalies: list[dict[str, Any]] = []

    with engine.connect() as conn:
        org_row = conn.execute(
            text("SELECT organization_id FROM businesses WHERE id = :biz"),
            {"biz": business_id},
        ).fetchone()
        org_id = org_row[0] if org_row else "default_org"

        entries = [
            dict(r._mapping)
            for r in conn.execute(
                text(
                    """
                    SELECT id, business_id, chain_sequence, hash_version, entry_number,
                           entry_date, accounting_date, period_id, currency, source_type,
                           source_id, reversal_of_id, description, memo, total_debit,
                           total_credit, created_by, posted_by, posted_at, is_self_approved,
                           entry_hash, prev_hash, signature_hex, signature_key_id
                    FROM finance_journal_entries
                    WHERE business_id = :biz AND status IN ('POSTED', 'REVERSED')
                    ORDER BY chain_sequence ASC NULLS LAST, posted_at ASC, id ASC
                    """
                ),
                {"biz": business_id},
            ).fetchall()
        ]

        lines_by_entry: dict[str, list[dict[str, Any]]] = {}
        if entries:
            line_rows = conn.execute(
                text(
                    """
                    SELECT journal_entry_id, line_number, account_id,
                           debit_amount, credit_amount, description, memo
                    FROM finance_journal_lines
                    WHERE business_id = :biz
                    ORDER BY journal_entry_id, line_number ASC
                    """
                ),
                {"biz": business_id},
            ).fetchall()
            for lr in line_rows:
                d = dict(lr._mapping)
                lines_by_entry.setdefault(d["journal_entry_id"], []).append(d)
    engine.dispose()

    seen_sequences: set[int] = set()
    seen_prev_hashes: set[str] = set()
    expected_prev_hash = "GENESIS"
    expected_seq = 1
    hash_by_seq: dict[int, str] = {}

    for entry in entries:
        seq = entry.get("chain_sequence")
        eid = entry["id"]
        enum = entry["entry_number"]

        if seq is None:
            anomalies.append({"code": "LEDGER_GAP_DETECTED", "entry_id": eid, "entry_number": enum, "detail": "Missing chain_sequence"})
        else:
            seq = int(seq)
            if seq in seen_sequences:
                anomalies.append({"code": "LEDGER_FORK_DETECTED", "entry_id": eid, "entry_number": enum, "detail": f"Duplicate chain_sequence {seq}"})
            seen_sequences.add(seq)
            if seq != expected_seq:
                anomalies.append({"code": "LEDGER_GAP_DETECTED", "entry_id": eid, "entry_number": enum, "detail": f"Expected sequence {expected_seq}, got {seq}"})
                expected_seq = seq
            expected_seq += 1

        stored_prev = entry.get("prev_hash") or "GENESIS"
        if stored_prev != expected_prev_hash:
            if stored_prev in seen_prev_hashes:
                anomalies.append({"code": "LEDGER_FORK_DETECTED", "entry_id": eid, "entry_number": enum, "detail": f"Forked prev_hash {stored_prev}"})
            else:
                anomalies.append({"code": "LEDGER_SEQUENCE_INVERTED", "entry_id": eid, "entry_number": enum, "detail": f"prev_hash mismatch: expected {expected_prev_hash}, got {stored_prev}"})
        seen_prev_hashes.add(stored_prev)

        entry_lines = lines_by_entry.get(eid, [])
        hv = int(entry.get("hash_version") or 1)
        if hv == 2:
            recalculated = _compute_v2_hash(entry, entry_lines, stored_prev)
        else:
            recalculated = _compute_v1_hash(entry, entry_lines, stored_prev)

        if recalculated != entry.get("entry_hash"):
            anomalies.append({"code": "LEDGER_CONTENT_CORRUPTED", "entry_id": eid, "entry_number": enum, "detail": "Canonical hash mismatch"})

        sig_hex = entry.get("signature_hex")
        if sig_hex:
            key_bytes = _resolve_key(business_id, org_id, entry.get("signature_key_id"))
            expected_sig = SigningKeyManager.sign_digest(key_bytes, entry.get("entry_hash") or "")
            if not hmac.compare_digest(expected_sig, sig_hex):
                anomalies.append({"code": "LEDGER_SIGNATURE_INVALID", "entry_id": eid, "entry_number": enum, "detail": "HMAC signature verification failed"})

        if seq is not None and entry.get("entry_hash"):
            hash_by_seq[seq] = entry["entry_hash"]
        expected_prev_hash = entry.get("entry_hash") or expected_prev_hash

    # External checkpoint tail-truncation verification
    if checkpoint_file and Path(checkpoint_file).exists():
        latest_cp: dict[str, Any] | None = None
        for line in Path(checkpoint_file).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("business_id") == business_id:
                latest_cp = rec
        if latest_cp is not None:
            cp_body = {
                "business_id": latest_cp["business_id"],
                "last_sequence": latest_cp["last_sequence"],
                "head_hash": latest_cp["head_hash"],
                "timestamp": latest_cp["timestamp"],
            }
            cp_key = _resolve_key(business_id, org_id, latest_cp.get("key_id"))
            if not hmac.compare_digest(SigningKeyManager.sign_digest(cp_key, canonical_sha256(cp_body)), latest_cp.get("signature_hex", "")):
                anomalies.append({"code": "LEDGER_SIGNATURE_INVALID", "detail": "External checkpoint signature invalid"})
            cp_seq = int(latest_cp["last_sequence"])
            last_db_seq = max(hash_by_seq.keys()) if hash_by_seq else 0
            if last_db_seq < cp_seq or hash_by_seq.get(cp_seq) != latest_cp["head_hash"]:
                anomalies.append({"code": "LEDGER_TRUNCATION_DETECTED", "detail": f"External checkpoint seq {cp_seq} not matched in DB (db_last={last_db_seq})"})

    return {
        "business_id": business_id,
        "verification_timestamp": normalize_timestamp_utc(datetime.now(UTC)),
        "total_posted_entries": len(entries),
        "chain_status": "VALID" if not anomalies else "COMPROMISED",
        "verified_head_hash": entries[-1]["entry_hash"] if entries else None,
        "first_sequence": entries[0].get("chain_sequence") if entries else None,
        "last_sequence": entries[-1].get("chain_sequence") if entries else None,
        "anomalies_detected": len(anomalies),
        "anomalies": anomalies,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Independent NEXUS Ledger Chain Verifier")
    parser.add_argument("--database-url", required=True, help="SQLAlchemy database URL")
    parser.add_argument("--business-id", required=True, help="Tenant business ID")
    parser.add_argument("--checkpoint-file", default=None, help="Optional external checkpoint JSONL path")
    args = parser.parse_args()

    report = verify_ledger_chain(args.database_url, args.business_id, args.checkpoint_file)
    print(json.dumps(report, indent=2))
    return 0 if report["chain_status"] == "VALID" else 2


if __name__ == "__main__":
    raise SystemExit(main())
