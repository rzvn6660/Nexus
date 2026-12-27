"""WP-53: Selective Field-Level Authenticated Encryption (reuses `app.core.kms`).

Features:
- Reuses `EnvelopeEncryptionEngine` (AES-256-GCM, 12-byte CSPRNG nonce, KMS DEK wrapping).
- Versioned prefix envelope `ENC:v1:<json>` so existing plaintext values remain
  readable during controlled, opt-in migrations.
- Strict tenant + entity + field AAD binding prevents cross-tenant or cross-column
  ciphertext transplant attacks.
- Key rotation via `rotate_field_value(...)` without logging plaintext.
- Fails closed on missing/invalid/revoked keys or tampered ciphertext.
"""

from __future__ import annotations

from typing import Any

from app.core.kms import (
    CredentialDecryptionError,
    KMSError,
    KMSProvider,
    EnvelopeEncryptionEngine,
    get_kms_provider,
)
from app.core.security_events import SEC_ENCRYPTION_FAILURE, emit_security_event

ENVELOPE_PREFIX_V1 = "ENC:v1:"

# Explicit data classification inventory — encrypt selectively, NEVER indiscriminately.
FIELD_CLASSIFICATION_INVENTORY: dict[str, dict[str, str]] = {
    "hr_employees.personal_email": {"classification": "RESTRICTED_PII", "encrypt": "YES_OPT_IN"},
    "hr_employees.personal_phone": {"classification": "RESTRICTED_PII", "encrypt": "YES_OPT_IN"},
    "hr_employees.address": {"classification": "RESTRICTED_PII", "encrypt": "YES_OPT_IN"},
    "hr_employees.emergency_contact_phone": {"classification": "RESTRICTED_PII", "encrypt": "YES_OPT_IN"},
    "hr_employees.national_id_masked": {"classification": "RESTRICTED_PII", "encrypt": "MASKED_AT_SOURCE"},
    "procurement_supplier_profiles.bank_account_last4": {"classification": "RESTRICTED_FINANCIAL", "encrypt": "MASKED_AT_SOURCE"},
    "connector_credentials.secret_payload": {"classification": "CONFIDENTIAL_CREDENTIAL", "encrypt": "ALREADY_ENVELOPE_ENCRYPTED"},
    "hr_employees.legal_name": {"classification": "INTERNAL_DIRECTORY", "encrypt": "NO_SEARCHABLE"},
    "hr_employees.work_email": {"classification": "INTERNAL_DIRECTORY", "encrypt": "NO_SEARCHABLE"},
    "hr_payroll_runs.total_gross": {"classification": "RESTRICTED_FINANCIAL_AGG", "encrypt": "NO_SQL_AGG_RBAC_AND_RLS"},
    "products.unit_cost": {"classification": "OPERATIONAL", "encrypt": "NO_SQL_AGG"},
}


def is_encrypted_field(value: str | None) -> bool:
    """Return True if value already uses a versioned NEXUS encryption envelope."""
    return isinstance(value, str) and value.startswith(ENVELOPE_PREFIX_V1)


def encrypt_field_value(
    plaintext: str | None,
    *,
    business_id: str,
    entity_type: str,
    field_name: str,
    kms_provider: KMSProvider | None = None,
    kms_key_id: str = "local_kms_vault",
) -> str | None:
    """Encrypt a single sensitive string field bound to `(business_id, entity_type, field_name)`."""
    if plaintext is None:
        return None
    if is_encrypted_field(plaintext):
        return plaintext
    if not business_id or not entity_type or not field_name:
        raise KMSError("Tenant and field binding identifiers are required for field encryption.")
    provider = kms_provider or get_kms_provider()
    try:
        envelope_json = EnvelopeEncryptionEngine.encrypt_credentials(
            credential_dict={"v": plaintext},
            business_id=business_id,
            provider=entity_type,
            provider_account_id=field_name,
            kms_provider=provider,
            kms_key_id=kms_key_id,
        )
        return f"{ENVELOPE_PREFIX_V1}{envelope_json}"
    except KMSError as exc:
        emit_security_event(
            SEC_ENCRYPTION_FAILURE,
            severity="ERROR",
            business_id=business_id,
            target=f"{entity_type}.{field_name}",
            outcome="ERROR",
            details={"op": "encrypt", "error_type": type(exc).__name__},
        )
        raise


def decrypt_field_value(
    stored: str | None,
    *,
    business_id: str,
    entity_type: str,
    field_name: str,
    kms_provider: KMSProvider | None = None,
    allow_legacy_plaintext: bool = True,
) -> str | None:
    """Decrypt a versioned `ENC:v1:` field value, failing closed on tamper/AAD/key errors."""
    if stored is None:
        return None
    if not is_encrypted_field(stored):
        if allow_legacy_plaintext:
            return stored
        raise CredentialDecryptionError("Unencrypted legacy plaintext value rejected by policy.")
    raw_envelope = stored[len(ENVELOPE_PREFIX_V1) :]
    provider = kms_provider or get_kms_provider()
    try:
        payload = EnvelopeEncryptionEngine.decrypt_credentials(
            envelope_str=raw_envelope,
            business_id=business_id,
            provider=entity_type,
            provider_account_id=field_name,
            kms_provider=provider,
        )
        val = payload.get("v")
        if not isinstance(val, str):
            raise CredentialDecryptionError("Encrypted field envelope missing valid string payload.")
        return val
    except KMSError as exc:
        emit_security_event(
            SEC_ENCRYPTION_FAILURE,
            severity="ERROR",
            business_id=business_id,
            target=f"{entity_type}.{field_name}",
            outcome="DENIED",
            details={"op": "decrypt", "error_type": type(exc).__name__},
        )
        raise


def rotate_field_value(
    stored: str | None,
    *,
    business_id: str,
    entity_type: str,
    field_name: str,
    current_kms: KMSProvider,
    new_kms: KMSProvider,
    new_kms_key_id: str,
) -> str | None:
    """Re-encrypt an existing `ENC:v1:` value (or legacy plaintext) under a new key version."""
    if stored is None:
        return None
    plaintext = decrypt_field_value(
        stored,
        business_id=business_id,
        entity_type=entity_type,
        field_name=field_name,
        kms_provider=current_kms,
        allow_legacy_plaintext=True,
    )
    return encrypt_field_value(
        plaintext,
        business_id=business_id,
        entity_type=entity_type,
        field_name=field_name,
        kms_provider=new_kms,
        kms_key_id=new_kms_key_id,
    )


def get_field_encryption_status() -> dict[str, Any]:
    """Return honest runtime status of field-level encryption without claiming cloud KMS."""
    import os

    provider_req = (os.getenv("KMS_PROVIDER") or os.getenv("NEXUS_KMS_PROVIDER") or "local").strip().lower()
    cloud_configured = provider_req in ("aws", "gcp", "vault")
    return {
        "status": "NOT_CONFIGURED" if not cloud_configured else "CONFIGURED_UNVERIFIED",
        "envelope_version": "ENC:v1",
        "algorithm": "AES-256-GCM",
        "provider_requested": provider_req,
        "external_kms_verified": False,
        "classified_field_count": len(FIELD_CLASSIFICATION_INVENTORY),
    }
