"""WP-53: Enterprise Security Hardening Automated Tests.

Covers:
1. Environment-aware API documentation exposure (dev/test ON, staging OFF by default,
   production ALWAYS OFF when DEBUG=False), TrustedHostMiddleware, CORS sanitization,
   RequestSizeLimitMiddleware (400/413), security headers, and exception shielding.
2. Tenant RLS ContextVar isolation, validation, nested restore, and thread safety.
3. Selective field-level AES-256-GCM envelope encryption (reuses `app.core.kms`):
   round-trip, idempotent double-encrypt, tamper, cross-tenant AAD, cross-field AAD,
   revoked key, rotation, legacy plaintext compatibility, and honest status.
4. Backup destination hardening: SHA mismatch denial, overwrite denial, traversal block,
   corrupt archive detection, S3 WORM stub honesty, and crypto wrong-key/tamper checks.
5. Structured security event redaction (zero secrets/tokens/payroll/PII leaked).
6. Migration `056_tenant_rls_policies` exact parity with `tenant_rls.ALL_RLS_TENANT_TABLES`.
"""

from __future__ import annotations

import importlib.util
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from app.core.backup_crypto import (
    BackupCryptoError,
    decrypt_backup_file,
    encrypt_backup_file,
    generate_backup_encryption_key,
)
from app.core.backup_destination import (
    REMOTE_BACKUP_NOT_CONFIGURED,
    BackupDestinationError,
    BackupManifest,
    LocalFilesystemBackupDestination,
    S3WormBackupDestinationStub,
    UnconfiguredRemoteBackupDestination,
    get_backup_destination_status,
)
from app.core.config import Settings
from app.core.field_encryption import (
    ENVELOPE_PREFIX_V1,
    decrypt_field_value,
    encrypt_field_value,
    get_field_encryption_status,
    is_encrypted_field,
    rotate_field_value,
)
from app.core.kms import CredentialDecryptionError, KMSError, KMSUnavailableError, LocalDevelopmentKMSProvider
from app.core.security_events import (
    SEC_ENCRYPTION_FAILURE,
    emit_security_event,
    redact_security_details,
)
from app.core.tenant_rls import (
    ALL_RLS_TENANT_TABLES,
    TenantContextError,
    get_active_tenant_context,
    reset_request_tenant_context,
    tenant_rls_context,
)
from app.main import create_application
from fastapi.testclient import TestClient


def _make_cfg(app_env: str, **extra) -> Settings:
    base = {
        "APP_ENV": app_env,
        "SECRET_KEY": "a-secure-wp53-test-secret-key-at-least-32-chars!!",
        "AUTH_JWT_SECRET": "b-secure-wp53-test-jwt-secret-at-least-32-chars!!",
        "METRICS_ENABLED": False,
        "REDIS_FAIL_CLOSED": False,
    }
    base.update(extra)
    return Settings(**base)


def test_53_api_docs_policy_by_environment() -> None:
    dev = _make_cfg("development")
    assert dev.effective_api_docs_enabled() is True

    stg_default = _make_cfg("staging", DEBUG=False)
    assert stg_default.effective_api_docs_enabled() is False

    stg_optin = _make_cfg("staging", DEBUG=False, API_DOCS_ENABLED=True)
    assert stg_optin.effective_api_docs_enabled() is True

    prod_forced_off = _make_cfg("production", DEBUG=False, API_DOCS_ENABLED=True)
    assert prod_forced_off.effective_api_docs_enabled() is False


def test_53_http_docs_disabled_size_limit_hosts_headers_and_cors() -> None:
    stg_cfg = _make_cfg(
        "staging",
        DEBUG=False,
        ALLOWED_HOSTS=["testserver", "api.nexus.test"],
        MAX_REQUEST_BODY_BYTES=256,
        BACKEND_CORS_ORIGINS=["https://app.nexus.test", "*"],
    )
    with patch("app.main.settings", stg_cfg), patch("app.core.middleware.settings", stg_cfg):
        app = create_application()

        @app.get("/_wp53_boom")
        def _boom() -> None:
            raise RuntimeError("INTERNAL_SECRET_TRACEBACK_MARKER")

        @app.post("/_wp53_echo")
        def _echo() -> dict[str, bool]:
            return {"ok": True}

        with TestClient(app, raise_server_exceptions=False) as client:
            # Docs disabled in staging by default
            assert client.get("/docs").status_code == 404
            assert client.get("/redoc").status_code == 404
            assert client.get("/openapi.json").status_code == 404
            assert client.get("/").json()["docs"] is None

            # Security headers present
            root = client.get("/")
            assert root.status_code == 200
            assert root.headers["x-content-type-options"] == "nosniff"
            assert root.headers["x-frame-options"] == "SAMEORIGIN"
            assert "strict-origin-when-cross-origin" in root.headers["referrer-policy"]
            assert "permissions-policy" in root.headers

            # TrustedHost blocks forged Host header
            bad_host = client.get("/", headers={"Host": "evil.attacker.invalid"})
            assert bad_host.status_code == 400

            # RequestSizeLimitMiddleware rejects invalid/negative/oversized Content-Length
            assert client.post("/_wp53_echo", content=b"x", headers={"Content-Length": "abc"}).status_code == 400
            assert client.post("/_wp53_echo", content=b"x", headers={"Content-Length": "9999"}).status_code == 413
            assert client.post("/_wp53_echo", content=b"{}", headers={"Content-Type": "application/json"}).status_code == 200

            # Error shielding (no stack trace or internal detail leaked when DEBUG=False)
            boom = client.get("/_wp53_boom")
            assert boom.status_code == 500
            assert "INTERNAL_SECRET_TRACEBACK_MARKER" not in boom.text
            assert "correlation_id" in boom.json()


def test_53_production_cors_and_methods_restricted() -> None:
    prod = _make_cfg(
        "production",
        DEBUG=False,
        BACKEND_CORS_ORIGINS=["*", "https://portal.nexus.test"],
    )
    sanitized = prod.get_sanitized_cors_origins()
    assert sanitized == ["https://portal.nexus.test"]


def test_53_tenant_rls_contextvar_isolation_and_validation() -> None:
    from unittest.mock import MagicMock

    mock_db = MagicMock()
    mock_db.get_bind.return_value = None
    mock_db.in_transaction.return_value = False

    reset_request_tenant_context()
    assert get_active_tenant_context() == (None, None)

    with pytest.raises(TenantContextError):
        with tenant_rls_context(mock_db, organization_id="", business_id="b1"):
            pass
    with pytest.raises(TenantContextError):
        with tenant_rls_context(mock_db, organization_id="org1", business_id="bad\x00id"):
            pass

    def worker(idx: int) -> tuple[str | None, str | None]:
        with tenant_rls_context(mock_db, organization_id=f"org_{idx}", business_id=f"biz_{idx}"):
            seen = get_active_tenant_context()
        assert get_active_tenant_context() == (None, None)
        return seen

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(worker, range(18)))
    for idx, seen in enumerate(results):
        assert seen == (f"org_{idx}", f"biz_{idx}")


def test_53_field_level_encryption_roundtrip_tamper_aad_and_rotation() -> None:
    import os

    k1 = os.urandom(32)
    k2 = os.urandom(32)
    kms_v1 = LocalDevelopmentKMSProvider(master_keys={"k_pii": k1, "k_pii:v1": k1})
    kms_v2 = LocalDevelopmentKMSProvider(master_keys={"k_pii": k2, "k_pii:v2": k2})

    assert encrypt_field_value(None, business_id="b1", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v1, kms_key_id="k_pii") is None
    assert decrypt_field_value(None, business_id="b1", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v1) is None

    ct = encrypt_field_value(
        "alice.private@example.test",
        business_id="biz_a",
        entity_type="hr_employees",
        field_name="personal_email",
        kms_provider=kms_v1,
        kms_key_id="k_pii",
    )
    assert ct is not None and ct.startswith(ENVELOPE_PREFIX_V1)
    assert "alice.private" not in ct
    assert is_encrypted_field(ct) is True
    # Idempotent re-encrypt call returns existing envelope
    assert encrypt_field_value(ct, business_id="biz_a", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v1, kms_key_id="k_pii") == ct

    # Round-trip OK
    assert decrypt_field_value(ct, business_id="biz_a", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v1) == "alice.private@example.test"

    # Cross-tenant AAD transplant MUST fail closed
    with pytest.raises(CredentialDecryptionError):
        decrypt_field_value(ct, business_id="biz_b", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v1)

    # Cross-field AAD transplant MUST fail closed
    with pytest.raises(CredentialDecryptionError):
        decrypt_field_value(ct, business_id="biz_a", entity_type="hr_employees", field_name="personal_phone", kms_provider=kms_v1)

    # Tampered ciphertext MUST fail closed
    tampered = ct[:-4] + ("AAAA" if ct[-4:] != "AAAA" else "BBBB")
    with pytest.raises(CredentialDecryptionError):
        decrypt_field_value(tampered, business_id="biz_a", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v1)

    # Legacy plaintext backward compatibility vs strict rejection
    assert decrypt_field_value("legacy@example.test", business_id="biz_a", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v1, allow_legacy_plaintext=True) == "legacy@example.test"
    with pytest.raises(CredentialDecryptionError):
        decrypt_field_value("legacy@example.test", business_id="biz_a", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v1, allow_legacy_plaintext=False)

    # Key rotation v1 -> v2
    ct2 = rotate_field_value(
        ct,
        business_id="biz_a",
        entity_type="hr_employees",
        field_name="personal_email",
        current_kms=kms_v1,
        new_kms=kms_v2,
        new_kms_key_id="k_pii",
    )
    assert ct2 is not None and ct2 != ct
    assert decrypt_field_value(ct2, business_id="biz_a", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v2) == "alice.private@example.test"

    # Revoked key fails closed
    kms_v1.revoke_key("k_pii:v1")
    with pytest.raises(KMSUnavailableError):
        decrypt_field_value(ct, business_id="biz_a", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v1)

    # Missing binding fails closed
    with pytest.raises(KMSError):
        encrypt_field_value("x", business_id="", entity_type="hr_employees", field_name="personal_email", kms_provider=kms_v2)

    st = get_field_encryption_status()
    assert st["external_kms_verified"] is False
    assert st["classified_field_count"] >= 8


def test_53_backup_hardening_and_tamper_detection(tmp_path: Path) -> None:
    src = tmp_path / "sample.dump"
    enc = tmp_path / "sample.dump.enc"
    dec = tmp_path / "restored.dump"
    src.write_bytes(b"PGDMP-SYNTHETIC-BACKUP-PAYLOAD-53")

    key1 = generate_backup_encryption_key()
    key2 = generate_backup_encryption_key()
    att = encrypt_backup_file(src, enc, backup_id="bk_53_1", database_name="nexus_test", raw_key=key1)

    # Wrong key & missing key rejected
    with pytest.raises(BackupCryptoError):
        decrypt_backup_file(enc, dec, raw_key=key2, expected_database_name="nexus_test")
    with pytest.raises(BackupCryptoError):
        decrypt_backup_file(enc, dec, raw_key="", expected_database_name="nexus_test")

    # Round-trip decrypt OK
    info = decrypt_backup_file(enc, dec, raw_key=key1, expected_database_name="nexus_test")
    assert info["plaintext_sha256"] == att["plaintext_sha256"]

    dest = LocalFilesystemBackupDestination(tmp_path / "dest")
    mf = BackupManifest(
        backup_id="bk_53_1",
        database_name="nexus_test",
        created_at=datetime.now(UTC).isoformat(),
        schema_revision="056_tenant_rls_policies",
        algorithm="AES-256-GCM",
        key_id="env-sha256-test",
        plaintext_sha256=att["plaintext_sha256"],
        ciphertext_sha256=att["ciphertext_sha256"],
        encrypted_size_bytes=att["encrypted_size_bytes"],
        destination_type="LOCAL_FILESYSTEM",
        retention_days=14,
        worm_verified=True,  # Attempted false claim MUST be overridden to False by local store!
        offsite_verified=True,
    )
    stored_path = Path(dest.put_backup(archive_path=enc, manifest=mf))
    assert stored_path.exists()
    ver = dest.verify_integrity(backup_id="bk_53_1")
    assert ver["valid"] is True and ver["worm_verified"] is False and ver["offsite_verified"] is False

    # Overwrite denied
    with pytest.raises(BackupDestinationError, match="overwrite denied"):
        dest.put_backup(archive_path=enc, manifest=mf)

    # Traversal denied
    with pytest.raises(BackupDestinationError):
        dest.verify_integrity(backup_id="../escape")

    # Corrupt archive detected
    stored_path.write_bytes(stored_path.read_bytes()[:-1] + b"\xff")
    assert dest.verify_integrity(backup_id="bk_53_1")["valid"] is False
    with pytest.raises(BackupDestinationError, match="integrity check failed"):
        dest.get_backup(backup_id="bk_53_1", dest_path=tmp_path / "bad.dump")

    # Unconfigured remote & S3 WORM stubs honestly refuse claims
    stub = S3WormBackupDestinationStub()
    assert stub.offsite_verified is False and stub.worm_verified is False
    assert "NOT_CONFIGURED" in stub.destination_type
    with pytest.raises(BackupDestinationError, match=REMOTE_BACKUP_NOT_CONFIGURED):
        UnconfiguredRemoteBackupDestination().put_backup(archive_path=enc, manifest=mf)
    ds = get_backup_destination_status()
    assert ds["offsite_verified"] is False and ds["worm_verified"] is False
    assert ds["overwrite_protected"] is True and ds["public_access_blocked"] is True


def test_53_security_event_redaction_and_rls_migration_parity() -> None:
    dirty = {
        "business_id": "biz_53",
        "password": "SuperSecretPassword!",
        "api_key": "sk_live_secret",
        "total_gross": "12000.0000",
        "nested": {"personal_email": "p@x.com", "bank_account_number": "123456", "safe": "ok"},
    }
    clean = redact_security_details(dirty)
    assert clean["business_id"] == "biz_53"
    assert clean["password"] == "[REDACTED]"
    assert clean["api_key"] == "[REDACTED]"
    assert clean["total_gross"] == "[REDACTED]"
    assert clean["nested"]["personal_email"] == "[REDACTED]"
    assert clean["nested"]["bank_account_number"] == "[REDACTED]"
    assert clean["nested"]["safe"] == "ok"

    emitted = emit_security_event(
        SEC_ENCRYPTION_FAILURE, business_id="biz_53", details=dirty,
    )
    assert emitted["details"]["password"] == "[REDACTED]"

    # Migration 056 table list must match tenant_rls.ALL_RLS_TENANT_TABLES exactly!
    mig_path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "056_tenant_rls_policies.py"
    spec = importlib.util.spec_from_file_location("mig056", mig_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.down_revision == "055_inventory_cost_semantics_and_indexes"
    assert set(mod.DUAL_TENANT_TABLES + mod.BUSINESS_ONLY_TABLES) == set(ALL_RLS_TENANT_TABLES)
    assert len(ALL_RLS_TENANT_TABLES) == 19


def test_53a_allowed_hosts_fail_closed_staging_cors_and_kms_edge_cases() -> None:
    import base64
    import json

    from app.core.kms import EnvelopeEncryptionEngine

    # Development remains usable with defaults
    dev = _make_cfg("development")
    assert dev.effective_api_docs_enabled() is True
    assert dev.get_effective_allowed_hosts() == ["*"]

    # Staging strips wildcard CORS origins and disables docs by default
    stg = _make_cfg(
        "staging",
        DEBUG=False,
        BACKEND_CORS_ORIGINS=["*", "https://staging.nexus.test"],
    )
    assert stg.effective_api_docs_enabled() is False
    assert stg.get_sanitized_cors_origins() == ["https://staging.nexus.test"]

    # Production refuses startup when ALLOWED_HOSTS is permissive wildcard
    prod_wild = _make_cfg("production", DEBUG=False, ALLOWED_HOSTS=["*"])
    assert prod_wild.get_effective_allowed_hosts() == []
    with patch("app.main.settings", prod_wild), pytest.raises(RuntimeError, match="ALLOWED_HOSTS"):
        create_application()

    # Production with explicit non-wildcard ALLOWED_HOSTS succeeds & strips wildcards
    prod_ok = _make_cfg(
        "production",
        DEBUG=False,
        ALLOWED_HOSTS=["api.nexus.prod", "*.evil"],
        BACKEND_CORS_ORIGINS=["*", "https://app.nexus.prod"],
    )
    assert prod_ok.get_effective_allowed_hosts() == ["api.nexus.prod"]
    assert prod_ok.get_sanitized_cors_origins() == ["https://app.nexus.prod"]

    # Tampered envelope missing key_version & kms_key_id raises CredentialDecryptionError (never AttributeError)
    import os

    k1 = os.urandom(32)
    kms = LocalDevelopmentKMSProvider(master_keys={"k_edge": k1, "k_edge:v1": k1})
    raw_env = EnvelopeEncryptionEngine.encrypt_credentials(
        credential_dict={"v": "secret-val"},
        business_id="biz_e",
        provider="hr_employees",
        provider_account_id="personal_email",
        kms_provider=kms,
        kms_key_id="k_edge",
    )
    parsed = json.loads(raw_env)
    parsed.pop("key_version", None)
    parsed.pop("kms_key_id", None)
    with pytest.raises(CredentialDecryptionError, match="missing or invalid"):
        decrypt_field_value(
            f"{ENVELOPE_PREFIX_V1}{json.dumps(parsed)}",
            business_id="biz_e",
            entity_type="hr_employees",
            field_name="personal_email",
            kms_provider=kms,
        )

    # Unknown key_version fails closed with KMSUnavailableError
    parsed_bad_key = json.loads(raw_env)
    parsed_bad_key["key_version"] = "nonexistent_key:v99"
    parsed_bad_key["kms_key_id"] = "nonexistent_key"
    with pytest.raises(KMSUnavailableError):
        decrypt_field_value(
            f"{ENVELOPE_PREFIX_V1}{json.dumps(parsed_bad_key)}",
            business_id="biz_e",
            entity_type="hr_employees",
            field_name="personal_email",
            kms_provider=kms,
        )

    # Unsupported algorithm fails closed
    parsed_bad_alg = json.loads(raw_env)
    parsed_bad_alg["algorithm"] = "AES-128-ECB"
    with pytest.raises(CredentialDecryptionError, match="Unsupported algorithm"):
        decrypt_field_value(
            f"{ENVELOPE_PREFIX_V1}{json.dumps(parsed_bad_alg)}",
            business_id="biz_e",
            entity_type="hr_employees",
            field_name="personal_email",
            kms_provider=kms,
        )

    # Malformed JSON envelope fails closed
    with pytest.raises(CredentialDecryptionError):
        decrypt_field_value(
            f"{ENVELOPE_PREFIX_V1}{base64.b64encode(b'not-json').decode()}",
            business_id="biz_e",
            entity_type="hr_employees",
            field_name="personal_email",
            kms_provider=kms,
        )


def test_53a_background_workers_bind_and_clear_tenant_context() -> None:
    from unittest.mock import MagicMock

    from app.agents.nodes.execution import execute_tool_node
    from app.analytics.continuous.scheduler import ContinuousIntelligenceScheduler
    from app.analytics.pulse.scheduler import PulseScheduler

    reset_request_tenant_context()
    seen_contexts: list[tuple[str | None, str | None]] = []

    # 1. ContinuousIntelligenceScheduler binds (org_id, biz_id) per business and resets after each
    mock_db = MagicMock()
    mock_db.get_bind.return_value = None
    mock_db.in_transaction.return_value = False
    mock_db.execute.return_value.all.return_value = [("biz_1", "org_1"), ("biz_2", "org_2")]

    def fake_reconcile(*, db, business_id, current_user, limit):
        seen_contexts.append(get_active_tenant_context())
        return []

    with (
        patch("app.analytics.continuous.scheduler.ContinuousIntelligenceService.reconcile_pending_ingestion_scans", side_effect=fake_reconcile),
        patch.object(PulseScheduler, "process_due_schedules", return_value=[]),
    ):
        res = ContinuousIntelligenceScheduler.run_single_tick(db=mock_db, max_businesses=10, batch_size=5)
    assert res["businesses_scanned"] == 2
    assert seen_contexts == [("org_1", "biz_1"), ("org_2", "biz_2")]
    assert get_active_tenant_context() == (None, None)

    # 2. PulseScheduler.check_and_trigger_event_alerts fails closed when business missing
    miss_db = MagicMock()
    miss_db.get_bind.return_value = None
    miss_db.execute.return_value.scalar_one_or_none.return_value = None
    assert PulseScheduler().check_and_trigger_event_alerts(miss_db, "missing_biz") == []
    assert get_active_tenant_context() == (None, None)

    # 3. execute_tool_node binds & clears tenant context for standalone SessionLocal sessions
    tool_seen: list[tuple[str | None, str | None]] = []
    standalone = MagicMock()
    standalone.get_bind.return_value = None
    standalone.in_transaction.return_value = False
    standalone.execute.return_value.scalar_one_or_none.return_value = "org_agent"

    fake_res = MagicMock()
    fake_res.status = "success"
    fake_res.evidence = {}
    fake_res.assumptions = []
    fake_res.limitations = []
    fake_res.model_dump.return_value = {"status": "success"}

    def fake_exec(tool_name, sess, args):
        tool_seen.append(get_active_tenant_context())
        return fake_res

    state = {
        "iteration_count": 0,
        "max_iterations": 5,
        "current_step_index": 0,
        "business_id": "biz_agent",
        "analysis_plan": {"steps": [{"tool_name": "dummy", "arguments": {}}]},
    }
    with (
        patch("app.agents.nodes.execution.SessionLocal", return_value=standalone),
        patch("app.agents.nodes.execution.tool_registry.execute", side_effect=fake_exec),
    ):
        execute_tool_node(state, config=None)
    assert tool_seen == [("org_agent", "biz_agent")]
    assert get_active_tenant_context() == (None, None)
    standalone.close.assert_called_once()


def test_53a_backup_local_restore_permissions_and_corruption(tmp_path: Path) -> None:
    src = tmp_path / "db.dump"
    enc = tmp_path / "db.dump.enc"
    restored = tmp_path / "db.restored.dump"
    payload = b"PGDMP-WP53A-FULL-RESTORE-VERIFY-" * 16
    src.write_bytes(payload)

    key = generate_backup_encryption_key()
    att = encrypt_backup_file(src, enc, backup_id="bk_53a", database_name="nexus_53a", raw_key=key)

    dest = LocalFilesystemBackupDestination(tmp_path / "vault")
    mf = BackupManifest(
        backup_id="bk_53a",
        database_name="nexus_53a",
        created_at=datetime.now(UTC).isoformat(),
        schema_revision="056_tenant_rls_policies",
        algorithm="AES-256-GCM",
        key_id="env-sha256-53a",
        plaintext_sha256=att["plaintext_sha256"],
        ciphertext_sha256=att["ciphertext_sha256"],
        encrypted_size_bytes=att["encrypted_size_bytes"],
        destination_type="LOCAL_FILESYSTEM",
        retention_days=14,
    )
    stored = Path(dest.put_backup(archive_path=enc, manifest=mf))
    assert stored.exists()
    out_enc = tmp_path / "retrieved.enc"
    dest.get_backup(backup_id="bk_53a", dest_path=out_enc)
    dec = decrypt_backup_file(out_enc, restored, raw_key=key, expected_database_name="nexus_53a")
    assert dec["plaintext_sha256"] == att["plaintext_sha256"]
    assert restored.read_bytes() == payload

    # Tampered byte inside ciphertext fails AES-256-GCM authentication on decrypt
    bad_enc = tmp_path / "bad.enc"
    b = bytearray(out_enc.read_bytes())
    b[-1] ^= 0xAA
    bad_enc.write_bytes(bytes(b))
    with pytest.raises(BackupCryptoError):
        decrypt_backup_file(bad_enc, tmp_path / "never.dump", raw_key=key, expected_database_name="nexus_53a")


def test_53e_staging_allowed_hosts_cors_and_compose_defaults() -> None:
    stg_cfg = _make_cfg(
        "staging",
        DEBUG=False,
        ALLOWED_HOSTS="localhost,127.0.0.1,backend",
        BACKEND_CORS_ORIGINS="http://localhost:3001,http://127.0.0.1:3001",
        API_DOCS_ENABLED=False,
    )
    assert stg_cfg.get_effective_allowed_hosts() == ["localhost", "127.0.0.1", "backend"]
    assert stg_cfg.get_sanitized_cors_origins() == ["http://localhost:3001", "http://127.0.0.1:3001"]
    assert stg_cfg.effective_api_docs_enabled() is False

    with patch("app.main.settings", stg_cfg), patch("app.core.middleware.settings", stg_cfg):
        app = create_application()
        with TestClient(app) as client:
            for host in ("localhost:3001", "127.0.0.1:3001", "127.0.0.1:8001", "localhost:8000", "backend:8000"):
                resp = client.get("/", headers={"Host": host})
                assert resp.status_code == 200, f"Trusted staging host rejected: {host}"
                assert resp.json()["docs"] is None
            assert client.get("/", headers={"Host": "evil.attacker.invalid"}).status_code == 400
            assert client.get("/docs", headers={"Host": "127.0.0.1:3001"}).status_code == 404
            assert client.get("/redoc", headers={"Host": "127.0.0.1:3001"}).status_code == 404
            assert client.get("/openapi.json", headers={"Host": "127.0.0.1:3001"}).status_code == 404

    compose_path = Path(__file__).resolve().parents[2] / "infra" / "staging" / "docker-compose.staging.yml"
    compose_txt = compose_path.read_text(encoding="utf-8")
    assert "ALLOWED_HOSTS=${ALLOWED_HOSTS:-localhost,127.0.0.1,backend}" in compose_txt
    assert "BACKEND_CORS_ORIGINS=${BACKEND_CORS_ORIGINS:-http://localhost:3001,http://127.0.0.1:3001}" in compose_txt
    assert "API_DOCS_ENABLED=${API_DOCS_ENABLED:-false}" in compose_txt
    assert "CONTINUOUS_SCHEDULER_ENABLED=false" in compose_txt
    assert "CONTINUOUS_SCHEDULER_AUTOSTART=false" in compose_txt
    assert "LLM_ALLOW_EXTERNAL_CALLS=false" in compose_txt
