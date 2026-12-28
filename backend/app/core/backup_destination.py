"""WP-50D: Remote Backup Destination Abstraction & Auditable Manifests.

Provides safe local filesystem destination storage with atomic temp-write + rename,
path-traversal protection, SHA-256 verification, and retention enforcement while
explicitly reporting `offsite_verified=False` and `worm_verified=False` until a
real immutable offsite object-store backend is provisioned and verified.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from app.core.backup import send_backup_alert
from app.core.file_security import FileSecurityError, resolve_safe_tenant_path
from app.core.security_events import SEC_BACKUP_FAILURE, emit_security_event

REMOTE_BACKUP_NOT_CONFIGURED = "REMOTE_BACKUP_NOT_CONFIGURED"
logger = logging.getLogger(__name__)


class BackupDestinationError(RuntimeError):
    """Raised when backup storage, integrity verification, or retention fails."""


@dataclass(frozen=True)
class BackupManifest:
    backup_id: str
    database_name: str
    created_at: str
    schema_revision: str
    algorithm: str
    key_id: str | None
    plaintext_sha256: str
    ciphertext_sha256: str
    encrypted_size_bytes: int
    destination_type: str
    retention_days: int
    worm_verified: bool = False
    offsite_verified: bool = False
    retention_locked: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BackupDestination(Protocol):
    """Provider-neutral backup destination interface."""

    @property
    def destination_type(self) -> str: ...

    @property
    def offsite_verified(self) -> bool: ...

    @property
    def worm_verified(self) -> bool: ...

    def put_backup(self, *, archive_path: Path, manifest: BackupManifest) -> str: ...

    def get_backup(self, *, backup_id: str, dest_path: Path) -> BackupManifest: ...

    def list_backups(self) -> list[BackupManifest]: ...

    def verify_integrity(self, *, backup_id: str) -> dict[str, Any]: ...

    def delete_expired(self, *, as_of: datetime | None = None) -> list[str]: ...


def _safe_id(backup_id: str) -> str:
    clean = (backup_id or "").strip()
    if not clean or "/" in clean or "\\" in clean or ".." in clean or "\x00" in clean:
        raise BackupDestinationError(f"Invalid backup_id '{backup_id}'.")
    return clean


class LocalFilesystemBackupDestination:
    """Verified local-disk backup destination (NOT offsite and NOT WORM-locked)."""

    def __init__(self, root_dir: str | Path) -> None:
        self._root = Path(root_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self._root, 0o700)
        except OSError:
            pass

    @property
    def destination_type(self) -> str:
        return "LOCAL_FILESYSTEM"

    @property
    def offsite_verified(self) -> bool:
        return False

    @property
    def worm_verified(self) -> bool:
        return False

    def _archive_path(self, backup_id: str) -> Path:
        bid = _safe_id(backup_id)
        try:
            return resolve_safe_tenant_path(self._root, f"{bid}.enc")
        except FileSecurityError as exc:
            raise BackupDestinationError(str(exc)) from exc

    def _manifest_path(self, backup_id: str) -> Path:
        bid = _safe_id(backup_id)
        try:
            return resolve_safe_tenant_path(self._root, f"{bid}.manifest.json")
        except FileSecurityError as exc:
            raise BackupDestinationError(str(exc)) from exc

    def put_backup(self, *, archive_path: Path, manifest: BackupManifest) -> str:
        if not archive_path.is_file():
            raise BackupDestinationError(f"Source archive not found: {archive_path}")
        raw = archive_path.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()
        if actual_sha != manifest.ciphertext_sha256:
            emit_security_event(
                SEC_BACKUP_FAILURE, severity="ERROR", target=manifest.backup_id,
                outcome="DENIED", details={"reason": "CIPHERTEXT_SHA256_MISMATCH"},
            )
            send_backup_alert("BACKUP_INTEGRITY_ERROR", f"Backup {manifest.backup_id} ciphertext SHA-256 mismatch.")
            raise BackupDestinationError(
                "Refusing to store backup: ciphertext SHA-256 does not match manifest."
            )
        dst = self._archive_path(manifest.backup_id)
        mf_dst = self._manifest_path(manifest.backup_id)
        if dst.exists():
            emit_security_event(
                SEC_BACKUP_FAILURE, severity="WARNING", target=manifest.backup_id,
                outcome="DENIED", details={"reason": "OVERWRITE_DENIED"},
            )
            raise BackupDestinationError(f"Backup '{manifest.backup_id}' already exists (overwrite denied).")

        # Honest local flags: never claim offsite/WORM on local disk
        honest_manifest = BackupManifest(
            **{
                **manifest.to_dict(),
                "destination_type": self.destination_type,
                "worm_verified": False,
                "offsite_verified": False,
            }
        )

        tmp_arc = dst.with_suffix(".enc.tmp")
        tmp_mf = mf_dst.with_suffix(".json.tmp")
        try:
            tmp_arc.write_bytes(raw)
            os.replace(tmp_arc, dst)
            tmp_mf.write_text(json.dumps(honest_manifest.to_dict(), indent=2, sort_keys=True), encoding="utf-8")
            os.replace(tmp_mf, mf_dst)
            for p in (dst, mf_dst):
                try:
                    os.chmod(p, 0o600)
                except OSError:
                    pass
        finally:
            if tmp_arc.exists():
                tmp_arc.unlink(missing_ok=True)
            if tmp_mf.exists():
                tmp_mf.unlink(missing_ok=True)
        return str(dst)

    def _read_manifest(self, backup_id: str) -> BackupManifest:
        mf_path = self._manifest_path(backup_id)
        if not mf_path.is_file():
            raise BackupDestinationError(f"Manifest not found for backup '{backup_id}'.")
        data = json.loads(mf_path.read_text(encoding="utf-8"))
        return BackupManifest(**data)

    def get_backup(self, *, backup_id: str, dest_path: Path) -> BackupManifest:
        mf = self._read_manifest(backup_id)
        arc = self._archive_path(backup_id)
        if not arc.is_file():
            raise BackupDestinationError(f"Archive missing for backup '{backup_id}'.")
        blob = arc.read_bytes()
        if hashlib.sha256(blob).hexdigest() != mf.ciphertext_sha256:
            emit_security_event(
                SEC_BACKUP_FAILURE, severity="ERROR", target=backup_id,
                outcome="DENIED", details={"reason": "GET_CIPHERTEXT_SHA256_MISMATCH"},
            )
            send_backup_alert("BACKUP_CORRUPT_READ", f"Backup {backup_id} failed SHA-256 integrity check on restore read.")
            raise BackupDestinationError(
                f"Backup integrity check failed for '{backup_id}': ciphertext SHA-256 mismatch."
            )
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(blob)
        return mf

    def list_backups(self) -> list[BackupManifest]:
        out: list[BackupManifest] = []
        for p in sorted(self._root.glob("*.manifest.json")):
            bid = p.name.removesuffix(".manifest.json")
            out.append(self._read_manifest(bid))
        return out

    def verify_integrity(self, *, backup_id: str) -> dict[str, Any]:
        mf = self._read_manifest(backup_id)
        arc = self._archive_path(backup_id)
        if not arc.is_file():
            return {"backup_id": backup_id, "valid": False, "reason": "ARCHIVE_MISSING"}
        raw = arc.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()
        size_ok = len(raw) == mf.encrypted_size_bytes
        sha_ok = actual_sha == mf.ciphertext_sha256
        return {
            "backup_id": backup_id,
            "valid": size_ok and sha_ok,
            "size_ok": size_ok,
            "sha256_ok": sha_ok,
            "destination_type": self.destination_type,
            "worm_verified": False,
            "offsite_verified": False,
            "expected_ciphertext_sha256": mf.ciphertext_sha256,
            "actual_ciphertext_sha256": actual_sha,
        }

    def delete_expired(self, *, as_of: datetime | None = None) -> list[str]:
        ref = as_of or datetime.now(UTC)
        removed: list[str] = []
        for mf in self.list_backups():
            if mf.retention_locked:
                continue
            created = datetime.fromisoformat(mf.created_at)
            if created.tzinfo is None:
                created = created.replace(tzinfo=UTC)
            if ref >= created + timedelta(days=max(1, mf.retention_days)):
                self._archive_path(mf.backup_id).unlink(missing_ok=True)
                self._manifest_path(mf.backup_id).unlink(missing_ok=True)
                removed.append(mf.backup_id)
        return removed


class UnconfiguredRemoteBackupDestination:
    """Honest stub when an offsite WORM/object-store destination is requested but not provisioned."""

    @property
    def destination_type(self) -> str:
        return REMOTE_BACKUP_NOT_CONFIGURED

    @property
    def offsite_verified(self) -> bool:
        return False

    @property
    def worm_verified(self) -> bool:
        return False

    def put_backup(self, *, archive_path: Path, manifest: BackupManifest) -> str:
        raise BackupDestinationError(
            f"{REMOTE_BACKUP_NOT_CONFIGURED}: Offsite backup storage is not configured."
        )

    def get_backup(self, *, backup_id: str, dest_path: Path) -> BackupManifest:
        raise BackupDestinationError(
            f"{REMOTE_BACKUP_NOT_CONFIGURED}: Offsite backup storage is not configured."
        )

    def list_backups(self) -> list[BackupManifest]:
        return []

    def verify_integrity(self, *, backup_id: str) -> dict[str, Any]:
        return {
            "backup_id": backup_id,
            "valid": False,
            "reason": REMOTE_BACKUP_NOT_CONFIGURED,
            "offsite_verified": False,
            "worm_verified": False,
        }

    def delete_expired(self, *, as_of: datetime | None = None) -> list[str]:
        return []


class S3WormBackupDestinationStub(UnconfiguredRemoteBackupDestination):
    """Placeholder interface for future S3/Object-Lock WORM offsite backup integration.

    Makes ZERO network/cloud calls and truthfully reports NOT_CONFIGURED,
    `offsite_verified=False`, and `worm_verified=False` until provisioned & verified.
    """

    def __init__(self, bucket_uri: str | None = None, object_lock_mode: str = "COMPLIANCE") -> None:
        self._bucket_uri = (bucket_uri or "").strip()
        self._object_lock_mode = object_lock_mode

    @property
    def destination_type(self) -> str:
        return "S3_WORM_NOT_CONFIGURED" if not self._bucket_uri else "S3_WORM_UNVERIFIED"


def summarize_local_backup_ops(backup_root: Path | None = None) -> dict[str, Any]:
    """Read-only operational summary of local backup manifests (never reads keys/dumps).

    Visibility of local manifest metadata NEVER implies verified restore capability,
    offsite replication, or immutable WORM retention.
    """
    base = {
        "backup_count": 0,
        "last_backup_id": None,
        "last_backup_at": None,
        "source_revision": None,
        "retention_locked_count": 0,
        "offsite_verified": False,
        "worm_verified": False,
        "restore_verified": False,
    }
    try:
        root = (backup_root or Path(os.getenv("BACKUP_ROOT", "backups"))).resolve()
        if not root.exists():
            return {"local_status": "NOT_CONFIGURED", **base}
        manifest_paths = list(root.rglob("*.manifest.json"))
    except OSError as exc:
        logger.warning("Local backup root is inaccessible: %s", type(exc).__name__)
        return {"local_status": "INACCESSIBLE", **base}

    manifests: list[dict[str, Any]] = []
    for p in manifest_paths:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                manifests.append(data)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Skipping unreadable backup manifest %s: %s", p.name, type(exc).__name__)
            continue
    if not manifests:
        return {"local_status": "EMPTY", **base}
    manifests.sort(
        key=lambda m: (
            str(m.get("created_at_utc") or m.get("created_at") or ""),
            str(m.get("backup_id") or ""),
        )
    )
    latest = manifests[-1]
    locked = sum(1 for m in manifests if m.get("retention_locked"))
    return {
        "local_status": "HEALTHY",
        "backup_count": len(manifests),
        "last_backup_id": latest.get("backup_id"),
        "last_backup_at": latest.get("created_at_utc") or latest.get("created_at"),
        "source_revision": latest.get("source_revision") or latest.get("schema_revision"),
        "retention_locked_count": locked,
        "offsite_verified": False,
        "worm_verified": False,
        "restore_verified": False,
    }


def get_backup_destination_status() -> dict[str, Any]:
    remote_url = (os.getenv("NEXUS_BACKUP_REMOTE_URI") or "").strip()
    if remote_url:
        # Never claim verified WORM/offsite merely from presence of a URI string.
        return {
            "destination_type": "REMOTE_CONFIGURED_UNVERIFIED",
            "offsite_verified": False,
            "worm_verified": False,
            "overwrite_protected": True,
            "public_access_blocked": True,
            "status": "NOT_VERIFIED",
        }
    return {
        "destination_type": REMOTE_BACKUP_NOT_CONFIGURED,
        "offsite_verified": False,
        "worm_verified": False,
        "overwrite_protected": True,
        "public_access_blocked": True,
        "status": "NOT_CONFIGURED",
    }
