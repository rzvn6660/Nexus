"""WP-48 Comprehensive Security, IAM Revocation, Audit, File Security & Health Tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from app.api.v1.endpoints import approvals, bi, health, organizations
from app.core.backup_crypto import (
    BackupCryptoError,
    decrypt_backup_file,
    encrypt_backup_file,
    generate_backup_encryption_key,
)
from app.core.database import get_db, get_db_session
from app.core.file_security import (
    FileSecurityError,
    resolve_safe_tenant_path,
    sanitize_download_filename,
    validate_upload_file,
)
from app.models.base import Base
from app.models.finance.audit import AuditImmutabilityError, FinancialAuditEvent
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def db() -> Generator[Session, None, None]:
    Base.metadata.create_all(bind=engine)
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module")
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(organizations.router, prefix="/api/v1/organizations")
    app.include_router(health.router, prefix="/api/v1/health")
    app.include_router(bi.router, prefix="/api/v1/bi")
    app.include_router(approvals.router, prefix="/api/v1/approvals")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp48_a", name="WP48 Alpha", slug="wp48-a", status="active")
    org_b = Organization(id="org_wp48_b", name="WP48 Beta", slug="wp48-b", status="active")
    db.add_all([org_a, org_b])
    db.flush()

    biz_a = Business(id="biz_wp48_a", organization_id=org_a.id, name="Alpha48", currency="AED", status="active")
    biz_b = Business(id="biz_wp48_b", organization_id=org_b.id, name="Beta48", currency="USD", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> tuple[str, int, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True, is_verified=True, token_version=0)
        db.add(u)
        db.flush()
        m = OrganizationMembership(user_id=u.id, organization_id=org_id, role=role)
        db.add(m)
        db.flush()
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id, token_version=0)
        return u.id, m.id, {"Authorization": f"Bearer {tok}"}

    u_owner, m_owner, h_owner = mk_user("u48_owner", "owner@wp48.test", org_a.id, "owner")
    u_admin, m_admin, h_admin = mk_user("u48_admin", "admin@wp48.test", org_a.id, "admin")
    u_mem, m_mem, h_mem = mk_user("u48_mem", "mem@wp48.test", org_a.id, "member")
    u_other, _, h_other = mk_user("u48_other", "other@wp48.test", org_b.id, "owner")
    db.commit()
    return {
        "org_a": org_a.id, "org_b": org_b.id, "biz_a": biz_a.id, "biz_b": biz_b.id,
        "u_owner": u_owner, "m_owner": m_owner, "h_owner": h_owner,
        "u_admin": u_admin, "m_admin": m_admin, "h_admin": h_admin,
        "u_mem": u_mem, "m_mem": m_mem, "h_mem": h_mem,
        "u_other": u_other, "h_other": h_other,
    }


def test_wp48_iam_revocation_role_escalation_and_audit_chain(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    oa, ob, ba, bb = env["org_a"], env["org_b"], env["biz_a"], env["biz_b"]
    ho, ha, hm, hx = env["h_owner"], env["h_admin"], env["h_mem"], env["h_other"]

    # 1. Cross-tenant membership & security-audit isolation
    assert client.get(f"/api/v1/organizations/{oa}/members", headers=hx).status_code == 403
    assert client.get(f"/api/v1/organizations/{oa}/security-audit", headers=hx).status_code == 403
    assert client.get(f"/api/v1/organizations/{oa}/security-audit", headers=hm).status_code == 403
    assert client.get(f"/api/v1/bi/{ba}/executive", headers=hx).status_code == 403
    assert client.get(f"/api/v1/bi/{bb}/executive", headers=hx).status_code == 200
    assert client.get(f"/api/v1/approvals/{ba}/workflows", headers=hx).status_code == 403

    # 2. Operational health restricted to owner/admin & truthful states
    assert client.get("/api/v1/health/operations", headers=hm).status_code == 403
    ops = client.get("/api/v1/health/operations", headers=ho)
    assert ops.status_code == 200, ops.text
    subs = ops.json()["subsystems"]
    assert isinstance(subs["scheduler"]["enabled"], bool)
    assert subs["api"]["status"] == "HEALTHY"
    assert subs["database"]["status"] in ("HEALTHY", "UNAVAILABLE")
    assert subs["backup_encryption"]["restore_drill"] == "NOT_VERIFIED_RUNTIME"

    # 3. Admin cannot promote self/member to owner/admin or suspend users
    assert client.patch(f"/api/v1/organizations/{oa}/members/{env['m_mem']}", json={"role": "admin"}, headers=ha).status_code == 403
    assert client.post(f"/api/v1/organizations/{oa}/members/{env['m_mem']}/suspend", headers=ha).status_code == 403
    # Owner cannot suspend self or last owner
    assert client.post(f"/api/v1/organizations/{oa}/members/{env['m_owner']}/suspend", headers=ho).status_code == 403

    # 4. Role change rotates token_version -> old JWT immediately rejected 401!
    r_role = client.patch(f"/api/v1/organizations/{oa}/members/{env['m_mem']}", json={"role": "viewer"}, headers=ho)
    assert r_role.status_code == 200, r_role.text
    assert client.get(f"/api/v1/bi/{ba}/executive", headers=hm).status_code == 401

    # 5. Suspend user revokes session immediately -> reactivate restores account state
    r_sus = client.post(f"/api/v1/organizations/{oa}/members/{env['m_admin']}/suspend", headers=ho)
    assert r_sus.status_code == 200 and r_sus.json()["suspended"] is True
    assert client.get(f"/api/v1/organizations/{oa}/members", headers=ha).status_code in (401, 403)
    assert client.post(f"/api/v1/organizations/{oa}/members/{env['m_admin']}/activate", headers=ho).status_code == 200

    # 6. Membership audit events are hash-chained & strictly append-only!
    aud = client.get(f"/api/v1/organizations/{oa}/security-audit", headers=ho)
    assert aud.status_code == 200
    items = aud.json()["items"]
    cats = {i["event_category"] for i in items}
    assert {"ORG_MEMBER_ROLE_UPDATE", "ORG_MEMBER_SUSPEND", "ORG_MEMBER_ACTIVATE"}.issubset(cats)
    assert all(i["event_hash"] for i in items)
    ev = db.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == ba)).scalars().first()
    assert ev is not None
    ev.rationale = "tamper"
    with pytest.raises(AuditImmutabilityError):
        db.flush()
    db.rollback()
    assert ob


def test_wp48_file_security_and_backup_crypto_controls(tmp_path: Path) -> None:
    # Filename CRLF / path traversal / quote sanitization
    assert sanitize_download_filename('../../etc/passwd\r\nSet-Cookie: evil=1"x') == "passwd_Set-Cookie_ evil=1_x"
    assert sanitize_download_filename("") == "document.bin"

    # Upload validation: executable, embedded extension, fake PDF magic, oversized, empty
    with pytest.raises(FileSecurityError):
        validate_upload_file("shell.exe", b"MZ123")
    with pytest.raises(FileSecurityError):
        validate_upload_file("invoice.php.pdf", b"%PDF-1.4")
    with pytest.raises(FileSecurityError):
        validate_upload_file("fake.pdf", b"not-a-pdf")
    with pytest.raises(FileSecurityError):
        validate_upload_file("empty.txt", b"")
    with pytest.raises(FileSecurityError):
        validate_upload_file("big.txt", b"x" * 20, max_bytes=10)
    ok = validate_upload_file("contract.pdf", b"%PDF-1.7 valid body")
    assert ok["extension"] == ".pdf" and len(str(ok["sha256_hash"])) == 64

    # Path traversal containment
    root = tmp_path / "storage"
    root.mkdir()
    with pytest.raises(FileSecurityError):
        resolve_safe_tenant_path(root, "../secret.txt")
    with pytest.raises(FileSecurityError):
        resolve_safe_tenant_path(root, "/etc/passwd")
    assert resolve_safe_tenant_path(root, "biz_a/contract.pdf").is_relative_to(root.resolve())

    # Backup AES-256-GCM encryption & tamper detection
    key = generate_backup_encryption_key()
    src = tmp_path / "plain.dump"
    enc = tmp_path / "plain.dump.enc"
    dec = tmp_path / "restored.dump"
    src.write_bytes(b"PGDMP-SYNTHETIC-WP48-PAYLOAD")
    att = encrypt_backup_file(src, enc, backup_id="wp48_t", database_name="nexus_wp48_test", raw_key=key)
    assert att["algorithm"] == "AES-256-GCM"
    # Wrong key fails closed
    with pytest.raises(BackupCryptoError):
        decrypt_backup_file(enc, dec, raw_key=generate_backup_encryption_key())
    # Tampered ciphertext fails closed
    blob = bytearray(enc.read_bytes())
    blob[-1] ^= 0xFF
    bad_enc = tmp_path / "tampered.enc"
    bad_enc.write_bytes(bytes(blob))
    with pytest.raises(BackupCryptoError):
        decrypt_backup_file(bad_enc, dec, raw_key=key)
    # Valid decrypt recovers exact bytes
    res = decrypt_backup_file(enc, dec, raw_key=key, expected_database_name="nexus_wp48_test")
    assert dec.read_bytes() == src.read_bytes()
    assert res["plaintext_sha256"] == att["plaintext_sha256"]
