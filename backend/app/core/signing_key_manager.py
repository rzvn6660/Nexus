"""
Secure Cryptographic Key Management & HKDF Key Derivation for Owner Approvals (Phase 8).

Implements:
1. Strict fail-closed key loading (rejects missing, default, placeholder, or undersized keys).
2. Keyfile filesystem permission auditing (fails closed on insecure world/group readable permissions).
3. RFC 5869 HKDF-SHA256 tenant key derivation (binds organization_id, business_id, and key_version).
4. Key rotation and version invalidation support.
5. Constant-time signature verification via hmac.compare_digest.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from pathlib import Path
import stat
from typing import Any, Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings

FORBIDDEN_KEY_MARKERS = (
    "change-me",
    "change-in-production",
    "placeholder",
    "insecure",
    "example",
    "default",
    "test-key",
    "nexus-insecure",
)

MIN_KEY_BYTES = 32


class SigningKeyError(RuntimeError):
    """Raised when owner signing material is missing, insecure, or fails verification."""


class SigningKeyManager:
    """Manages secret loading, filesystem permissions, HKDF derivation, and rotation for approvals."""

    @classmethod
    def verify_keyfile_permissions(cls, path: Path) -> None:
        """
        Verify that keyfile access is restricted to the local user only.
        Fails closed if the file is world-readable or group-readable on POSIX.
        """
        if not path.is_file():
            raise SigningKeyError(f"Owner signing keyfile not found at: {path}")

        # On POSIX systems, ensure file mode is 0600 or 0400 (no group or others access)
        if os.name == "posix":
            st_mode = path.stat().st_mode
            if st_mode & (stat.S_IRWXG | stat.S_IRWXO):
                raise SigningKeyError(
                    f"Insecure keyfile permissions on {path} ({oct(st_mode & 0o777)}). "
                    "Owner keyfile must be restricted to owner-only read (mode 0600 or 0400)."
                )

    @classmethod
    def get_root_signing_secret(cls, raw_override: Optional[str] = None) -> bytes:
        """
        Load root signing secret strictly from environment, keyfile, or settings.
        Fails closed on missing or placeholder keys; NEVER silently creates an insecure fallback key.
        """
        secret_str: Optional[str] = raw_override

        # 1. Environment variable NEXUS_OWNER_SIGNING_KEY
        if not secret_str:
            secret_str = os.getenv("NEXUS_OWNER_SIGNING_KEY")

        # 2. Keyfile path from NEXUS_OWNER_SIGNING_KEY_FILE
        if not secret_str:
            keyfile_env = os.getenv("NEXUS_OWNER_SIGNING_KEY_FILE")
            if keyfile_env:
                kf_path = Path(keyfile_env).resolve()
                cls.verify_keyfile_permissions(kf_path)
                secret_str = kf_path.read_text(encoding="utf-8").strip()

        # 3. Application settings SECRET_KEY
        if not secret_str and settings.SECRET_KEY:
            secret_str = settings.SECRET_KEY

        if not secret_str:
            raise SigningKeyError(
                "Owner signing secret missing. Set NEXUS_OWNER_SIGNING_KEY in environment or configure a secure keyfile."
            )

        val = secret_str.strip()
        low = val.lower()
        if any(marker in low for marker in FORBIDDEN_KEY_MARKERS):
            raise SigningKeyError(
                f"Owner signing secret rejected: contains insecure placeholder marker. Value must be a secure random key."
            )

        # Try base64 decoding (e.g. 32 random bytes urlsafe base64)
        key_bytes: bytes
        try:
            key_bytes = base64.urlsafe_b64decode(val.encode("ascii"))
        except Exception:
            try:
                key_bytes = base64.b64decode(val.encode("ascii"), validate=True)
            except Exception:
                # Direct UTF-8 bytes
                key_bytes = val.encode("utf-8")

        if len(key_bytes) < MIN_KEY_BYTES:
            raise SigningKeyError(
                f"Owner signing secret must be at least {MIN_KEY_BYTES} bytes (256 bits), got {len(key_bytes)} bytes."
            )

        if len(set(key_bytes)) < 8:
            raise SigningKeyError(
                "Owner signing secret rejected: insufficient entropy / byte diversity."
            )

        return key_bytes

    @classmethod
    def derive_tenant_signing_key(
        cls,
        business_id: str,
        organization_id: str,
        key_version: int = 1,
        raw_secret: Optional[str] = None,
    ) -> bytes:
        """
        Derive an isolated 256-bit tenant authorization key using RFC 5869 HKDF-SHA256.
        Cryptographically binds organization_id, business_id, and key_version into salt.
        """
        if not business_id or not organization_id:
            raise SigningKeyError("Both business_id and organization_id are required to derive tenant key.")
        if key_version < 1:
            raise SigningKeyError(f"Invalid key_version: {key_version}. Version must be >= 1.")

        root_secret = cls.get_root_signing_secret(raw_secret)
        salt = f"nexus:tenant:{organization_id}:{business_id}:v{key_version}".encode("utf-8")
        info = b"nexus_merchant_import_owner_authorization_v1"

        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            info=info,
        )
        return hkdf.derive(root_secret)

    @classmethod
    def get_key_id(cls, business_id: str, key_version: int = 1) -> str:
        """Generate human-readable tenant key identifier encoding version and workspace."""
        return f"k_v{key_version}_{business_id[:8]}"

    @classmethod
    def sign_digest(cls, tenant_key: bytes, challenge_digest: str) -> str:
        """Compute HMAC-SHA256 signature for a canonical challenge digest."""
        return hmac.new(tenant_key, challenge_digest.encode("utf-8"), hashlib.sha256).hexdigest()

    @classmethod
    def verify_signature(
        cls,
        tenant_key: bytes,
        challenge_digest: str,
        signature_hex: str,
    ) -> bool:
        """Verify HMAC-SHA256 signature using constant-time comparison."""
        expected_sig = cls.sign_digest(tenant_key, challenge_digest)
        return hmac.compare_digest(expected_sig, signature_hex)
