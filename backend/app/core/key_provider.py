"""WP-50D: Provider-neutral KMS / Key-Provider abstraction for backup & archive encryption.

Guarantees:
- Never hardcodes cryptographic keys.
- Never invents encryption protection or claims external KMS when using env vars.
- Never logs or serializes raw key bytes or secret strings.
- Distinguishes local env key material (`external_kms_verified=False`) from
  future external KMS providers.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.backup_crypto import BackupCryptoError, load_backup_encryption_key


@dataclass(frozen=True)
class KeyProviderStatus:
    provider_type: str
    configured: bool
    key_id: str | None
    external_kms_verified: bool
    notes: str


class KeyProvider(Protocol):
    """Abstract interface for retrieving symmetric data-encryption keys."""

    @property
    def provider_type(self) -> str: ...

    @property
    def is_configured(self) -> bool: ...

    @property
    def external_kms_verified(self) -> bool: ...

    def get_active_key_id(self) -> str: ...

    def get_key_bytes(self, key_id: str | None = None) -> bytes: ...

    def status(self) -> KeyProviderStatus: ...


class EnvKeyProvider:
    """Environment-variable key provider wrapping `NEXUS_BACKUP_ENCRYPTION_KEY`.

    Does NOT claim external KMS hardware backing or automated key rotation.
    """

    def __init__(self, env_var: str = "NEXUS_BACKUP_ENCRYPTION_KEY") -> None:
        self._env_var = env_var

    @property
    def provider_type(self) -> str:
        return "ENV_KEY_PROVIDER"

    @property
    def is_configured(self) -> bool:
        raw = (os.getenv(self._env_var) or "").strip()
        if not raw:
            return False
        try:
            load_backup_encryption_key(raw)
            return True
        except BackupCryptoError:
            return False

    @property
    def external_kms_verified(self) -> bool:
        return False

    def get_active_key_id(self) -> str:
        key = load_backup_encryption_key(os.getenv(self._env_var))
        # Non-reversible fingerprint so operators can identify rotation without leaking key material.
        fp = hashlib.sha256(key).hexdigest()[:12]
        explicit = (os.getenv("NEXUS_BACKUP_KEY_ID") or "").strip()
        return explicit if explicit else f"env-sha256-{fp}"

    def get_key_bytes(self, key_id: str | None = None) -> bytes:
        key = load_backup_encryption_key(os.getenv(self._env_var))
        if key_id and key_id != self.get_active_key_id():
            raise BackupCryptoError(
                f"Requested key_id '{key_id}' is not active in EnvKeyProvider (no key archive configured)."
            )
        return key

    def status(self) -> KeyProviderStatus:
        ok = self.is_configured
        return KeyProviderStatus(
            provider_type=self.provider_type,
            configured=ok,
            key_id=self.get_active_key_id() if ok else None,
            external_kms_verified=False,
            notes=(
                "Key loaded from environment variable; external KMS & automated rotation NOT configured."
                if ok
                else "NEXUS_BACKUP_ENCRYPTION_KEY is missing or invalid."
            ),
        )


class UnconfiguredKmsProvider:
    """Honest placeholder when operator requests an external KMS provider not yet integrated."""

    def __init__(self, provider_name: str) -> None:
        self._provider_name = provider_name or "EXTERNAL_KMS"

    @property
    def provider_type(self) -> str:
        return self._provider_name

    @property
    def is_configured(self) -> bool:
        return False

    @property
    def external_kms_verified(self) -> bool:
        return False

    def get_active_key_id(self) -> str:
        raise BackupCryptoError(f"KMS_NOT_CONFIGURED: Provider '{self._provider_name}' is not configured.")

    def get_key_bytes(self, key_id: str | None = None) -> bytes:
        raise BackupCryptoError(f"KMS_NOT_CONFIGURED: Provider '{self._provider_name}' is not configured.")

    def status(self) -> KeyProviderStatus:
        return KeyProviderStatus(
            provider_type=self._provider_name,
            configured=False,
            key_id=None,
            external_kms_verified=False,
            notes=f"KMS_NOT_CONFIGURED: External KMS provider '{self._provider_name}' requires operator integration.",
        )


def get_active_key_provider() -> KeyProvider:
    mode = (os.getenv("NEXUS_KMS_PROVIDER") or "env").strip().lower()
    if mode in ("", "env", "local_env"):
        return EnvKeyProvider()
    return UnconfiguredKmsProvider(mode.upper())


def serialize_key_provider_status(provider: KeyProvider | None = None) -> dict[str, Any]:
    st = (provider or get_active_key_provider()).status()
    return {
        "provider_type": st.provider_type,
        "configured": st.configured,
        "key_id": st.key_id,
        "external_kms_verified": st.external_kms_verified,
        "notes": st.notes,
    }
