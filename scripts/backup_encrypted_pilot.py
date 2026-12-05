"""
NEXUS Controlled Live Pilot — Encrypted Backup, Audit Checkpointing & Disposable Restore CLI.

Provides zero-cost, authenticated AES-256-GCM encryption at rest for PostgreSQL backups
using `app.core.backup_crypto`, exports HMAC-SHA256–signed governance audit checkpoints,
and supports disposable-only restore verification (refusing operational database names).

Usage:
    # Create encrypted backup + signed checkpoints:
    python scripts/backup_encrypted_pilot.py backup --container nexus_postgres_pilot --db nexus_pilot_db --user nexus_pilot_admin

    # Verify decrypt + SHA-256 + disposable pg_restore drill:
    python scripts/backup_encrypted_pilot.py verify-restore --archive backups/pilot/nexus_pilot_20261118.dump.enc --container nexus_postgres_pilot --user nexus_pilot_admin

Required environment variables:
    NEXUS_BACKUP_ENCRYPTION_KEY      Base64-encoded 32-byte AES-256 key (external to DB & backup dir)
    AUDIT_CHECKPOINT_SIGNING_SECRET  (Optional for checkpoint export) >=32-char HMAC-SHA256 secret
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.backup_crypto import decrypt_backup_file, encrypt_backup_file  # noqa: E402

PROTECTED_DB_NAMES = {
    "postgres",
    "template0",
    "template1",
    "nexus_db",
    "nexus_prod",
    "nexus_production",
    "nexus_pilot_db",
    "nexus_staging_db",
    "nexus_disposable_trial_db",
}


def _assert_disposable_target(db_name: str) -> None:
    clean = db_name.strip().lower()
    if clean in PROTECTED_DB_NAMES or not clean.startswith("nexus_disposable_restore_"):
        raise ValueError(
            f"SAFETY GUARDRAIL REFUSED TARGET '{db_name}': Restore drills may ONLY target "
            "disposable databases prefixed with 'nexus_disposable_restore_'."
        )


def cmd_backup(args: argparse.Namespace) -> int:
    ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    backup_id = f"nexus_pilot_{ts}"
    enc_path = out_dir / f"{backup_id}.dump.enc"
    manifest_path = out_dir / f"{backup_id}.manifest.json"

    container_tmp = f"/tmp/{backup_id}.dump"
    with tempfile.TemporaryDirectory() as tmpdir:
        plain_dump = Path(tmpdir) / f"{backup_id}.dump"
        try:
            subprocess.run(
                [
                    "docker",
                    "exec",
                    args.container,
                    "pg_dump",
                    "-U",
                    args.user,
                    "-F",
                    "c",
                    "-d",
                    args.db,
                    "-f",
                    container_tmp,
                ],
                check=True,
            )
            subprocess.run(
                ["docker", "cp", f"{args.container}:{container_tmp}", str(plain_dump)],
                check=True,
            )
        finally:
            subprocess.run(
                ["docker", "exec", args.container, "rm", "-f", container_tmp],
                check=False,
            )

        attestation = encrypt_backup_file(
            source_path=plain_dump,
            dest_path=enc_path,
            backup_id=backup_id,
            database_name=args.db,
        )
        # Overwrite and remove plaintext temp dump immediately
        plain_dump.write_bytes(b"\x00" * min(4096, plain_dump.stat().st_size))
        plain_dump.unlink(missing_ok=True)

    checkpoints: list[dict] = []
    signing_secret = (os.getenv("AUDIT_CHECKPOINT_SIGNING_SECRET") or "").strip()
    db_url = (os.getenv("DATABASE_URL") or "").strip()
    if signing_secret and db_url:
        from sqlalchemy import create_engine, select
        from sqlalchemy.orm import sessionmaker
        from app.models.history import GovernanceAuditEvent
        from app.services.governance_audit_service import GovernanceAuditService

        engine = create_engine(db_url)
        SessionLocal = sessionmaker(bind=engine)
        with SessionLocal() as db:
            biz_ids = db.execute(select(GovernanceAuditEvent.business_id).distinct()).scalars().all()
            for bid in biz_ids:
                checkpoints.append(
                    GovernanceAuditService.export_signed_checkpoint(
                        db=db,
                        business_id=bid,
                        signing_secret=signing_secret,
                    )
                )
        engine.dispose()

    manifest = {
        "backup_id": backup_id,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "encryption": attestation,
        "audit_checkpoints": checkpoints,
        "offsite_worm_status": "LOCAL_ONLY_REQUIRES_EXTERNAL_REPLICATION",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[OK] Encrypted backup created: {enc_path}")
    print(f"[OK] Ciphertext SHA-256:       {attestation['ciphertext_sha256']}")
    print(f"[OK] Signed audit checkpoints: {len(checkpoints)}")
    print(f"[OK] Manifest written:         {manifest_path}")
    return 0


def cmd_verify_restore(args: argparse.Namespace) -> int:
    ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    target_db = args.target_db or f"nexus_disposable_restore_{ts}"
    _assert_disposable_target(target_db)

    container_tmp = f"/tmp/{target_db}.dump"
    with tempfile.TemporaryDirectory() as tmpdir:
        dec_path = Path(tmpdir) / f"{target_db}.dump"
        dec_info = decrypt_backup_file(
            encrypted_path=args.archive,
            dest_path=dec_path,
            expected_database_name=args.expected_db,
        )
        print(f"[OK] AES-256-GCM authenticated decryption verified (SHA-256: {dec_info['plaintext_sha256']})")

        try:
            subprocess.run(
                [
                    "docker",
                    "exec",
                    args.container,
                    "psql",
                    "-U",
                    args.user,
                    "-d",
                    "postgres",
                    "-c",
                    f"DROP DATABASE IF EXISTS {target_db} WITH (FORCE);",
                    "-c",
                    f"CREATE DATABASE {target_db};",
                ],
                check=True,
            )
            subprocess.run(
                ["docker", "cp", str(dec_path), f"{args.container}:{container_tmp}"],
                check=True,
            )
            subprocess.run(
                [
                    "docker",
                    "exec",
                    args.container,
                    "pg_restore",
                    "-U",
                    args.user,
                    "-d",
                    target_db,
                    "--no-owner",
                    "--no-privileges",
                    container_tmp,
                ],
                check=True,
            )
            print(f"[OK] Disposable pg_restore completed into '{target_db}'")
        finally:
            subprocess.run(["docker", "exec", args.container, "rm", "-f", container_tmp], check=False)
            if not args.keep_disposable:
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        args.container,
                        "psql",
                        "-U",
                        args.user,
                        "-d",
                        "postgres",
                        "-c",
                        f"DROP DATABASE IF EXISTS {target_db} WITH (FORCE);",
                    ],
                    check=False,
                )
                print(f"[CLEANUP] Dropped disposable restore DB '{target_db}'")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="NEXUS Pilot Encrypted Backup & Disposable Restore Utility")
    sub = parser.add_subparsers(dest="command", required=True)

    p_b = sub.add_parser("backup", help="Create AES-256-GCM encrypted PostgreSQL backup and signed audit checkpoints")
    p_b.add_argument("--container", default="nexus_postgres_pilot")
    p_b.add_argument("--db", default="nexus_pilot_db")
    p_b.add_argument("--user", default="nexus_pilot_admin")
    p_b.add_argument("--output-dir", default="backups/pilot")
    p_b.set_defaults(func=cmd_backup)

    p_r = sub.add_parser("verify-restore", help="Decrypt and test-restore into a strictly disposable DB")
    p_r.add_argument("--archive", required=True)
    p_r.add_argument("--container", default="nexus_postgres_pilot")
    p_r.add_argument("--user", default="nexus_pilot_admin")
    p_r.add_argument("--expected-db", default=None)
    p_r.add_argument("--target-db", default=None)
    p_r.add_argument("--keep-disposable", action="store_true")
    p_r.set_defaults(func=cmd_verify_restore)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
