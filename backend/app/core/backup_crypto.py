"""
Authenticated Encryption at Rest for NEXUS Pilot Backups (AES-256-GCM).

Provides zero-cost, standards-based authenticated encryption for PostgreSQL dumps
and tenant data archives using 256-bit keys loaded strictly from external key material
(environment variable or restricted keyfile — never stored inside PostgreSQL or alongside
the encrypted archives).

Format (`.enc`):
  - Magic header (8 bytes): b"NXBKENC1"
  - AAD length (4 bytes big-endian uint32)
  - AAD JSON bytes (UTF-8 canonical JSON binding backup_id, database_name, created_at, sha256_plaintext)
  - Nonce (12 bytes CSPRNG)
  - Ciphertext + 16-byte GCM authentication tag
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC_HEADER = b"NXBKENC1"
NONCE_BYTES = 12
KEY_BYTES = 32

FORBIDDEN_KEY_MARKERS = (
    "change-me",
    "change-in-production",
    "placeholder",
    "insecure",
    "example",
    "default",
    "test-key",
)


class BackupCryptoError(RuntimeError):
    """Raised when backup encryption/decryption fails closed due to key, format, or tamper error."""


def load_backup_encryption_key(raw_key: str | None = None) -> bytes:
    """
    Load and validate a 256-bit AES key from argument or `NEXUS_BACKUP_ENCRYPTION_KEY`.

    Accepts standard/URL-safe base64 encoding of 32 random bytes (minimum 43/44 chars).
    Fails closed on missing, placeholder, or undersized keys.
    """
    val = (raw_key if raw_key is not None else os.getenv("NEXUS_BACKUP_ENCRYPTION_KEY") or "").strip()
    if not val:
        raise BackupCryptoError(
            "Backup encryption key missing. Set NEXUS_BACKUP_ENCRYPTION_KEY to a base64-encoded 32-byte key."
        )
    low = val.lower()
    if any(tok in low for tok in FORBIDDEN_KEY_MARKERS):
        raise BackupCryptoError(
            "Backup encryption key rejected: contains insecure placeholder marker."
        )
    try:
        key_bytes = base64.urlsafe_b64decode(val.encode("ascii"))
    except Exception:
        try:
            key_bytes = base64.b64decode(val.encode("ascii"), validate=True)
        except Exception as exc:  # noqa: BLE001
            raise BackupCryptoError(
                "Backup encryption key must be valid base64 encoding of 32 random bytes."
            ) from exc

    if len(key_bytes) != KEY_BYTES:
        raise BackupCryptoError(
            f"Backup encryption key must decode to exactly {KEY_BYTES} bytes (256 bits), got {len(key_bytes)} bytes."
        )
    if len(set(key_bytes)) < 8:
        raise BackupCryptoError(
            "Backup encryption key rejected: insufficient byte diversity."
        )
    return key_bytes


def generate_backup_encryption_key() -> str:
    """Generate a fresh CSPRNG 256-bit AES key encoded as URL-safe base64."""
    return base64.urlsafe_b64encode(os.urandom(KEY_BYTES)).decode("ascii")


def encrypt_backup_file(
    source_path: str | Path,
    dest_path: str | Path,
    *,
    backup_id: str,
    database_name: str,
    raw_key: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """
    Encrypt a plaintext backup archive to `dest_path` using AES-256-GCM with AAD metadata.

    Returns an attestation dictionary containing plaintext and ciphertext SHA-256 checksums.
    """
    key = load_backup_encryption_key(raw_key)
    src = Path(source_path)
    dst = Path(dest_path)
    if not src.is_file():
        raise BackupCryptoError(f"Plaintext backup file not found: {src}")

    plaintext = src.read_bytes()
    plaintext_sha256 = hashlib.sha256(plaintext).hexdigest()
    ts = created_at or datetime.now(UTC).isoformat()

    aad_dict = {
        "backup_id": backup_id,
        "database_name": database_name,
        "created_at": ts,
        "plaintext_sha256": plaintext_sha256,
        "plaintext_size_bytes": len(plaintext),
        "algorithm": "AES-256-GCM",
    }
    aad_bytes = json.dumps(aad_dict, sort_keys=True, separators=(",", ":")).encode("utf-8")
    nonce = os.urandom(NONCE_BYTES)

    aesgcm = AESGCM(key)
    ciphertext = aesgcm.encrypt(nonce, plaintext, aad_bytes)

    dst.parent.mkdir(parents=True, exist_ok=True)
    blob = MAGIC_HEADER + struct.pack(">I", len(aad_bytes)) + aad_bytes + nonce + ciphertext
    dst.write_bytes(blob)

    ciphertext_sha256 = hashlib.sha256(blob).hexdigest()
    return {
        "backup_id": backup_id,
        "database_name": database_name,
        "created_at": ts,
        "algorithm": "AES-256-GCM",
        "encrypted_file": str(dst),
        "encrypted_size_bytes": len(blob),
        "ciphertext_sha256": ciphertext_sha256,
        "plaintext_size_bytes": len(plaintext),
        "plaintext_sha256": plaintext_sha256,
    }


def decrypt_backup_file(
    encrypted_path: str | Path,
    dest_path: str | Path,
    *,
    raw_key: str | None = None,
    expected_database_name: str | None = None,
) -> dict[str, Any]:
    """
    Authenticate and decrypt an AES-256-GCM `.enc` backup file to `dest_path`.

    Fails closed if header, GCM authentication tag, SHA-256 plaintext hash, or
    optional `expected_database_name` binding fails verification.
    """
    key = load_backup_encryption_key(raw_key)
    enc = Path(encrypted_path)
    dst = Path(dest_path)
    if not enc.is_file():
        raise BackupCryptoError(f"Encrypted backup file not found: {enc}")

    blob = enc.read_bytes()
    min_len = len(MAGIC_HEADER) + 4 + NONCE_BYTES + 16
    if len(blob) < min_len or blob[: len(MAGIC_HEADER)] != MAGIC_HEADER:
        raise BackupCryptoError("Invalid encrypted backup format or magic header mismatch.")

    offset = len(MAGIC_HEADER)
    aad_len = struct.unpack(">I", blob[offset : offset + 4])[0]
    offset += 4
    if offset + aad_len + NONCE_BYTES + 16 > len(blob):
        raise BackupCryptoError("Corrupted encrypted backup header length.")

    aad_bytes = blob[offset : offset + aad_len]
    offset += aad_len
    nonce = blob[offset : offset + NONCE_BYTES]
    offset += NONCE_BYTES
    ciphertext = blob[offset:]

    try:
        aad_dict = json.loads(aad_bytes.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise BackupCryptoError("Corrupted encrypted backup AAD metadata.") from exc

    if expected_database_name and aad_dict.get("database_name") != expected_database_name:
        raise BackupCryptoError(
            f"Backup database mismatch: expected '{expected_database_name}', "
            f"archive bound to '{aad_dict.get('database_name')}'."
        )

    aesgcm = AESGCM(key)
    try:
        plaintext = aesgcm.decrypt(nonce, ciphertext, aad_bytes)
    except InvalidTag as exc:
        raise BackupCryptoError(
            "Backup decryption failed: GCM authentication tag mismatch (wrong key or tampered archive)."
        ) from exc

    actual_sha256 = hashlib.sha256(plaintext).hexdigest()
    expected_sha256 = aad_dict.get("plaintext_sha256")
    if expected_sha256 and actual_sha256 != expected_sha256:
        raise BackupCryptoError("Decrypted backup SHA-256 mismatch against authenticated metadata.")

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(plaintext)
    return {
        "aad": aad_dict,
        "decrypted_file": str(dst),
        "plaintext_sha256": actual_sha256,
        "plaintext_size_bytes": len(plaintext),
    }
