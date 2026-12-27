"""WP-53: Centralized structured security event emitter & strict log redaction.

Reuses NEXUS structured logging (`nexus.security`) without creating a duplicate
audit database table. Guarantees passwords, tokens, keys, authorization headers,
and payroll compensation values are never emitted in security logs.
"""

from __future__ import annotations

import json
from typing import Any

from app.core.logging import correlation_id_var, get_logger

security_logger = get_logger("nexus.security")

# Canonical security event identifiers
SEC_AUTH_FAILURE = "SEC_AUTH_FAILURE"
SEC_AUTHZ_DENIAL = "SEC_AUTHZ_DENIAL"
SEC_CROSS_TENANT_ATTEMPT = "SEC_CROSS_TENANT_ATTEMPT"
SEC_ROLE_CHANGE = "SEC_ROLE_CHANGE"
SEC_ENCRYPTION_FAILURE = "SEC_ENCRYPTION_FAILURE"
SEC_BACKUP_FAILURE = "SEC_BACKUP_FAILURE"
SEC_SENSITIVE_FILE_ACCESS = "SEC_SENSITIVE_FILE_ACCESS"
SEC_MAKER_CHECKER_VIOLATION = "SEC_MAKER_CHECKER_VIOLATION"
SEC_DOCS_BLOCKED = "SEC_DOCS_BLOCKED"

_REDACTED_KEY_MARKERS = (
    "password",
    "secret",
    "token",
    "authorization",
    "api_key",
    "apikey",
    "private_key",
    "encryption_key",
    "raw_key",
    "dek",
    "salary",
    "gross_pay",
    "net_pay",
    "total_gross",
    "total_net",
    "employer_cost",
    "national_id",
    "personal_email",
    "personal_phone",
    "bank_account",
    "iban",
)


def redact_security_details(details: dict[str, Any] | None) -> dict[str, Any]:
    """Recursively redact sensitive keys so secrets/PII/payroll never enter security logs."""
    if not details:
        return {}
    clean: dict[str, Any] = {}
    for k, v in details.items():
        lk = str(k).lower()
        if any(m in lk for m in _REDACTED_KEY_MARKERS):
            clean[k] = "[REDACTED]"
        elif isinstance(v, dict):
            clean[k] = redact_security_details(v)
        elif isinstance(v, list):
            clean[k] = [
                redact_security_details(item) if isinstance(item, dict) else item
                for item in v[:20]
            ]
        elif isinstance(v, str) and len(v) > 256:
            clean[k] = v[:256] + "...[truncated]"
        else:
            clean[k] = v
    return clean


def emit_security_event(
    event_id: str,
    *,
    severity: str = "WARNING",
    organization_id: str | None = None,
    business_id: str | None = None,
    actor_id: str | None = None,
    actor_role: str | None = None,
    target: str | None = None,
    outcome: str = "DENIED",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Emit a single tenant-aware, redacted structured security log event."""
    payload: dict[str, Any] = {
        "event_id": event_id,
        "correlation_id": correlation_id_var.get(),
        "outcome": outcome,
        "organization_id": organization_id,
        "business_id": business_id,
        "actor_id": actor_id,
        "actor_role": actor_role,
        "target": target,
        "details": redact_security_details(details),
    }
    msg = f"SECURITY_EVENT {json.dumps(payload, sort_keys=True, default=str)}"
    lvl = severity.upper()
    if lvl in ("ERROR", "CRITICAL"):
        security_logger.error(msg)
    elif lvl == "INFO":
        security_logger.info(msg)
    else:
        security_logger.warning(msg)
    return payload
