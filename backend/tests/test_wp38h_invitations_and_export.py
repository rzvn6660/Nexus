"""WP-38H isolated tests: Organization invitations and safe generic CSV export."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.api.deps import get_db_session
from app.api.v1.endpoints.gateway import _sanitize_csv_cell
from app.api.v1.endpoints.gateway import router as gateway_router
from app.api.v1.endpoints.organizations import router as org_router
from app.core.auth import get_current_user
from app.core.database import get_db_session as core_get_db_session
from app.models.base import Base
from app.models.finance.audit import FinancialAuditEvent
from app.models.tenant import (
    Business,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    UploadedDataset,
    UserIdentity,
)
from app.services.data_gateway_service import DataGatewayService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture()
def env(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()

    org_a = Organization(id=str(uuid4()), name="Org A", slug=f"org-a-{uuid4().hex[:6]}", status="active")
    org_b = Organization(id=str(uuid4()), name="Org B", slug=f"org-b-{uuid4().hex[:6]}", status="active")
    db.add_all([org_a, org_b])
    db.flush()
    biz_a = Business(id=str(uuid4()), organization_id=org_a.id, name="Biz A", industry="Retail", currency="AED")
    biz_b = Business(id=str(uuid4()), organization_id=org_b.id, name="Biz B", industry="Retail", currency="USD")
    db.add_all([biz_a, biz_b])
    db.flush()

    def _u(email: str) -> UserIdentity:
        u = UserIdentity(id=str(uuid4()), email=email, password_hash="x", full_name=email, is_active=True, token_version=0)
        db.add(u)
        db.flush()
        return u

    owner_a = _u("owner.a@nexus.test")
    admin_a = _u("admin.a@nexus.test")
    viewer_a = _u("viewer.a@nexus.test")
    invitee = _u("invitee@nexus.test")
    owner_b = _u("owner.b@nexus.test")
    db.add_all([
        OrganizationMembership(organization_id=org_a.id, user_id=owner_a.id, role="owner"),
        OrganizationMembership(organization_id=org_a.id, user_id=admin_a.id, role="admin"),
        OrganizationMembership(organization_id=org_a.id, user_id=viewer_a.id, role="viewer"),
        OrganizationMembership(organization_id=org_b.id, user_id=owner_b.id, role="owner"),
    ])
    db.commit()

    active_user = {"user": owner_a}

    app = FastAPI()
    app.include_router(org_router, prefix="/api/v1/organizations")
    app.include_router(gateway_router, prefix="/api/v1/gateway")

    def _override_db():
        yield db

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[core_get_db_session] = _override_db
    app.dependency_overrides[get_current_user] = lambda: active_user["user"]

    yield {
        "client": TestClient(app),
        "db": db,
        "org_a": org_a,
        "org_b": org_b,
        "biz_a": biz_a,
        "biz_b": biz_b,
        "owner_a": owner_a,
        "admin_a": admin_a,
        "viewer_a": viewer_a,
        "invitee": invitee,
        "owner_b": owner_b,
        "active_user": active_user,
        "tmp_path": tmp_path,
    }
    db.close()
    engine.dispose()


def test_csv_formula_injection_sanitizer():
    assert _sanitize_csv_cell("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert _sanitize_csv_cell("+1+1") == "'+1+1"
    assert _sanitize_csv_cell("-cmd") == "'-cmd"
    assert _sanitize_csv_cell("@evil") == "'@evil"
    assert _sanitize_csv_cell("safe text") == "safe text"
    assert _sanitize_csv_cell(None) == ""
    assert _sanitize_csv_cell(float("nan")) == ""


def test_invitation_lifecycle_security_and_audit(env):
    c, db = env["client"], env["db"]
    org_a, org_b = env["org_a"], env["org_b"]

    # Owner creates invitation (unregistered email allowed; no user enumeration; raw token not returned)
    env["active_user"]["user"] = env["owner_a"]
    r1 = c.post(f"/api/v1/organizations/{org_a.id}/invitations", json={"email": "new.person@nexus.test", "role": "viewer"})
    assert r1.status_code == 201
    assert "token" not in r1.json()
    assert r1.json()["status"] == "pending"

    # Duplicate existing member rejected
    assert c.post(f"/api/v1/organizations/{org_a.id}/invitations", json={"email": env["viewer_a"].email, "role": "viewer"}).status_code == 409

    # Admin cannot invite owner/admin
    env["active_user"]["user"] = env["admin_a"]
    assert c.post(f"/api/v1/organizations/{org_a.id}/invitations", json={"email": "x@nexus.test", "role": "owner"}).status_code == 403
    assert c.post(f"/api/v1/organizations/{org_a.id}/invitations", json={"email": "x@nexus.test", "role": "admin"}).status_code == 403

    # Viewer and cross-tenant Owner B blocked
    env["active_user"]["user"] = env["viewer_a"]
    assert c.get(f"/api/v1/organizations/{org_a.id}/invitations").status_code == 403
    env["active_user"]["user"] = env["owner_b"]
    assert c.get(f"/api/v1/organizations/{org_a.id}/invitations").status_code == 403
    assert c.post(f"/api/v1/organizations/{org_a.id}/invitations/{r1.json()['id']}/revoke").status_code == 403

    # Owner revokes invite
    env["active_user"]["user"] = env["owner_a"]
    rev = c.post(f"/api/v1/organizations/{org_a.id}/invitations/{r1.json()['id']}/revoke")
    assert rev.status_code == 200 and rev.json()["status"] == "revoked"

    # Direct accept of revoked/expired/wrong-email/valid/replayed tokens
    def _seed_inv(email: str, role: str, exp_delta: timedelta, revoked: bool = False) -> str:
        raw = secrets.token_urlsafe(32)
        db.add(OrganizationInvitation(
            organization_id=org_a.id,
            email=email,
            role=role,
            token_hash=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            invited_by_user_id=env["owner_a"].id,
            expires_at=datetime.now(UTC) + exp_delta,
            revoked_at=datetime.now(UTC) if revoked else None,
        ))
        db.commit()
        return raw

    rev_tok = _seed_inv(env["invitee"].email, "viewer", timedelta(days=1), revoked=True)
    exp_tok = _seed_inv(env["invitee"].email, "viewer", timedelta(minutes=-5))
    valid_tok = _seed_inv(env["invitee"].email, "member", timedelta(days=1))

    env["active_user"]["user"] = env["owner_b"]
    assert c.post("/api/v1/organizations/invitations/accept", json={"token": valid_tok}).status_code == 403

    env["active_user"]["user"] = env["invitee"]
    assert c.post("/api/v1/organizations/invitations/accept", json={"token": rev_tok}).status_code == 400
    assert c.post("/api/v1/organizations/invitations/accept", json={"token": exp_tok}).status_code == 400
    ok = c.post("/api/v1/organizations/invitations/accept", json={"token": valid_tok})
    assert ok.status_code == 200 and ok.json()["role"] == "member"
    # Replay rejected
    assert c.post("/api/v1/organizations/invitations/accept", json={"token": valid_tok}).status_code == 400

    # Ensure Org B unaffected
    assert db.execute(select(OrganizationMembership).where(
        OrganizationMembership.organization_id == org_b.id,
        OrganizationMembership.user_id == env["invitee"].id,
    )).scalar_one_or_none() is None

    cats = {e.event_category for e in db.execute(select(FinancialAuditEvent)).scalars().all()}
    assert {"ORG_INVITATION_CREATED", "ORG_INVITATION_REVOKED", "ORG_INVITATION_ACCEPTED"}.issubset(cats)


def test_generic_csv_export_security_and_audit(env, monkeypatch):
    c, db, tmp_path = env["client"], env["db"], env["tmp_path"]
    csv_file = tmp_path / "synth_export.csv"
    csv_file.write_text("name,amount,note\n=HYPERLINK(1),100.5,hello\n+bad,20,world\nthird,30,ok\n", encoding="utf-8")

    monkeypatch.setattr(DataGatewayService, "resolve_storage_path", classmethod(lambda cls, key: csv_file))

    ds = UploadedDataset(
        id=str(uuid4()),
        organization_id=env["org_a"].id,
        business_id=env["biz_a"].id,
        filename="synth_export.csv",
        file_type="csv",
        storage_key="synth_export.csv",
        file_size_bytes=csv_file.stat().st_size,
        content_hash="abc123",
        row_count=3,
        column_count=3,
        readiness_status="READY",
    )
    db.add(ds)
    db.commit()

    # Cross-tenant export denied
    env["active_user"]["user"] = env["owner_b"]
    assert c.get(f"/api/v1/gateway/datasets/{ds.id}/export").status_code == 403

    # Unknown column rejected
    env["active_user"]["user"] = env["viewer_a"]
    assert c.get(f"/api/v1/gateway/datasets/{ds.id}/export?columns=name,secret_col").status_code == 400

    # Viewer allowed export with explicit columns + max_rows + formula-injection neutralization
    res = c.get(f"/api/v1/gateway/datasets/{ds.id}/export?columns=name,amount&max_rows=2")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    lines = res.text.strip().splitlines()
    assert lines[0] == "name,amount"
    assert len(lines) == 3  # header + 2 rows
    assert lines[1].startswith("'=HYPERLINK(1),")
    assert lines[2].startswith("'+bad,")

    # Audit event recorded without cell contents
    ev = db.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.event_category == "DATASET_EXPORT")).scalar_one()
    assert ev.target_id == ds.id
    assert ev.change_summary["row_count"] == 2
    assert ev.change_summary["column_count"] == 2


def test_invitation_email_dispatch_resend_template_and_smtp_failure(env, monkeypatch):
    from app.analytics.pulse.notifications.base import NotificationPayload
    from app.analytics.pulse.notifications.email import EmailNotificationAdapter
    from app.api.v1.endpoints import organizations as org_ep

    outbox: list[dict[str, str]] = []
    monkeypatch.setattr(org_ep, "_invitation_email_sink", outbox)

    c, db = env["client"], env["db"]
    org_a = env["org_a"]
    env["active_user"]["user"] = env["owner_a"]

    # Create invitation -> dispatches email with raw token ONLY in email URL (not DB or API response)
    r1 = c.post(f"/api/v1/organizations/{org_a.id}/invitations", json={"email": env["invitee"].email, "role": "viewer"})
    assert r1.status_code == 201
    assert len(outbox) == 1
    assert "token" not in r1.json()
    first_tok = outbox[0]["accept_url"].split("token=", 1)[1]
    assert outbox[0]["organization_name"] == org_a.name

    # Resend -> revokes previous token and issues fresh email
    r2 = c.post(f"/api/v1/organizations/{org_a.id}/invitations/{r1.json()['id']}/resend")
    assert r2.status_code == 200
    assert len(outbox) == 2
    second_tok = outbox[1]["accept_url"].split("token=", 1)[1]
    assert first_tok != second_tok

    # Old token rejected, new token accepted
    env["active_user"]["user"] = env["invitee"]
    assert c.post("/api/v1/organizations/invitations/accept", json={"token": first_tok}).status_code == 400
    assert c.post("/api/v1/organizations/invitations/accept", json={"token": second_tok}).status_code == 200

    # Dedicated NEXUS invitation email template (zero Pulse text, HTML-escaped)
    adapter = EmailNotificationAdapter(from_email="no-reply@nexus.internal")
    p = NotificationPayload(
        report_id="inv_t",
        business_id="organization_invitation",
        business_name='Acme <Corp> & "Co"',
        report_title="Organization Invitation",
        period_label="Expires in 7 days",
        messaging_summary="Invite",
        executive_summary="Invite",
        report_url='http://127.0.0.1:3001/accept-invitation?token=tok&x="1"',
        recipient_name="User",
        recipient_destination="u@nexus.test",
        metadata={"purpose": "organization_invitation", "inviter_name": "Alice <Owner>", "role": "viewer"},
    )
    html_body = adapter._render_org_invitation_html(p)
    text_body = adapter._render_org_invitation_text(p)
    assert "NEXUS Workspace Invitation" in html_body
    assert "Accept Invitation" in html_body
    assert "Acme &lt;Corp&gt; &amp; &quot;Co&quot;" in html_body
    assert "Alice &lt;Owner&gt;" in html_body
    assert "NEXUS Pulse" not in html_body
    assert "NEXUS Pulse" not in text_body
    assert "expires in 7 days" in html_body.lower()

    # SMTP failure must not raise or break invitation integrity
    monkeypatch.setattr(org_ep, "_invitation_email_sink", None)
    monkeypatch.setenv("SMTP_HOST", "unreachable-mailpit.invalid")
    monkeypatch.setenv("SMTP_PORT", "1025")
    env["active_user"]["user"] = env["owner_a"]
    r_fail = c.post(f"/api/v1/organizations/{org_a.id}/invitations", json={"email": "smtp.fail@nexus.test", "role": "viewer"})
    assert r_fail.status_code == 201
    assert r_fail.json()["status"] == "pending"

    cats = {e.event_category for e in db.execute(select(FinancialAuditEvent)).scalars().all()}
    assert "ORG_INVITATION_RESENT" in cats
