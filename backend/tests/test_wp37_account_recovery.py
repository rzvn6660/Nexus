"""WP-37B Tests: Secure password reset, session invalidation, rate limiting & tenant isolation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import jwt
import pytest
from app.analytics.pulse.notifications.base import NotificationPayload
from app.analytics.pulse.notifications.email import EmailNotificationAdapter
from app.api.deps import get_db_session
from app.core.auth import get_optional_current_user
from app.core.config import settings
from app.core.rate_limit import auth_rate_limiter
from app.main import app
from app.models.base import Base
from app.models.tenant import (
    AuthRecoveryAuditEvent,
    Business,
    Organization,
    OrganizationMembership,
    PasswordResetToken,
    UserIdentity,
)
from app.services.auth_service import AuthService
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool


@pytest.fixture()
def recovery_env(tmp_path):
    db_file = tmp_path / "wp37_recovery.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        poolclass=NullPool,
    )
    # Ensure WAL journal mode so independent SQLite connections coordinate cleanly
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
        conn.exec_driver_sql("PRAGMA busy_timeout=15000")
        conn.commit()
    Base.metadata.create_all(
        bind=engine,
        tables=[
            UserIdentity.__table__,
            Organization.__table__,
            OrganizationMembership.__table__,
            Business.__table__,
            PasswordResetToken.__table__,
            AuthRecoveryAuditEvent.__table__,
        ],
    )
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    outbox: list[dict[str, str]] = []
    AuthService._recovery_email_sink = outbox
    with auth_rate_limiter._local_lock:
        auth_rate_limiter._local_records.clear()

    def _override_db():
        req_db = SessionLocal()
        try:
            yield req_db
        finally:
            req_db.close()

    app.dependency_overrides[get_db_session] = _override_db
    client = TestClient(app)

    tag = uuid4().hex[:8]
    user, org, biz = AuthService.signup(
        db=db,
        email=f"wp37_{tag}@nexus.test",
        password="OldPassword!123",
        full_name="WP37 Test User",
        organization_name=f"WP37 Org {tag}",
        business_name=f"WP37 Biz {tag}",
    )
    old_token = AuthService.create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=org.id,
        business_id=biz.id,
        token_version=user.token_version,
    )

    try:
        yield {
            "client": client,
            "db": db,
            "outbox": outbox,
            "user": user,
            "org": org,
            "biz": biz,
            "old_token": old_token,
        }
    finally:
        AuthService._recovery_email_sink = None
        with auth_rate_limiter._local_lock:
            auth_rate_limiter._local_records.clear()
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def _extract_token(reset_url: str) -> str:
    return parse_qs(urlparse(reset_url).query)["token"][0]


def test_account_enumeration_protection_and_hashed_storage(recovery_env):
    c, db, outbox, user = (
        recovery_env["client"],
        recovery_env["db"],
        recovery_env["outbox"],
        recovery_env["user"],
    )
    r_known = c.post("/api/v1/auth/forgot-password", json={"email": user.email})
    r_unknown = c.post("/api/v1/auth/forgot-password", json={"email": "missing@nexus.test"})

    assert r_known.status_code == 202
    assert r_unknown.status_code == 202
    assert r_known.json() == r_unknown.json()
    assert len(outbox) == 1
    assert outbox[0]["to"] == user.email

    raw_token = _extract_token(outbox[0]["reset_url"])
    row = db.execute(select(PasswordResetToken)).scalar_one()
    assert row.token_hash != raw_token
    assert row.token_hash == AuthService.hash_reset_token(raw_token)


def test_valid_reset_invalidates_prior_sessions_and_preserves_tenant_membership(recovery_env):
    c, db, outbox, user, org, old_token = (
        recovery_env["client"],
        recovery_env["db"],
        recovery_env["outbox"],
        recovery_env["user"],
        recovery_env["org"],
        recovery_env["old_token"],
    )
    # Pre-reset token works
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 200

    assert c.post("/api/v1/auth/forgot-password", json={"email": user.email}).status_code == 202
    raw_token = _extract_token(outbox[0]["reset_url"])

    # Reset succeeds
    res = c.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "NewStrongPassword!456"},
    )
    assert res.status_code == 200

    # Prior session globally invalidated via token_version
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 401

    # Old password rejected; new password accepted
    assert c.post("/api/v1/auth/login", json={"email": user.email, "password": "OldPassword!123"}).status_code == 401
    login_new = c.post("/api/v1/auth/login", json={"email": user.email, "password": "NewStrongPassword!456"})
    assert login_new.status_code == 200
    new_token = login_new.json()["access_token"]
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_token}"}).status_code == 200

    # Membership/role unchanged
    mem = db.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.organization_id == org.id,
        )
    ).scalar_one()
    assert mem.role == "owner"

    # Reuse rejected
    reuse = c.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherPassword!789"},
    )
    assert reuse.status_code == 400


def test_expired_and_invalid_tokens_rejected_with_audit(recovery_env):
    c, db, outbox, user = (
        recovery_env["client"],
        recovery_env["db"],
        recovery_env["outbox"],
        recovery_env["user"],
    )
    # Invalid token
    r_inv = c.post(
        "/api/v1/auth/reset-password",
        json={"token": "x" * 32, "new_password": "AnotherPassword!789"},
    )
    assert r_inv.status_code == 400

    # Expired token
    assert c.post("/api/v1/auth/forgot-password", json={"email": user.email}).status_code == 202
    raw_token = _extract_token(outbox[0]["reset_url"])
    row = db.execute(select(PasswordResetToken)).scalar_one()
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()

    r_exp = c.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherPassword!789"},
    )
    assert r_exp.status_code == 400

    events = {
        e.event_type
        for e in db.execute(select(AuthRecoveryAuditEvent)).scalars().all()
    }
    assert "PASSWORD_RESET_REJECTED_INVALID" in events
    assert "PASSWORD_RESET_REJECTED_EXPIRED" in events


def test_rate_limiting_and_logout_preserved(recovery_env):
    c, old_token = recovery_env["client"], recovery_env["old_token"]
    # Hit per-email limit (3 requests / 15 min)
    email = f"ratelimit_{uuid4().hex[:6]}@nexus.test"
    for _ in range(3):
        assert c.post("/api/v1/auth/forgot-password", json={"email": email}).status_code == 202
    r_limited = c.post("/api/v1/auth/forgot-password", json={"email": email})
    assert r_limited.status_code == 429

    # Existing logout still returns 200
    assert c.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {old_token}"}).status_code == 200


def test_configured_email_adapter_receives_valid_notification_payload(recovery_env):
    c, user = recovery_env["client"], recovery_env["user"]
    captured: list[NotificationPayload] = []

    def _fake_send(self, payload: NotificationPayload):
        assert isinstance(payload, NotificationPayload)
        assert payload.recipient_destination == user.email
        assert payload.report_url and "/reset-password?token=" in payload.report_url
        assert payload.metadata.get("purpose") == "password_reset"
        captured.append(payload)

    AuthService._recovery_email_sink = None
    with patch.object(EmailNotificationAdapter, "send_notification", new=_fake_send):
        res = c.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert res.status_code == 202
    assert len(captured) == 1


def test_email_delivery_failure_preserves_indistinguishable_202(recovery_env):
    c, user = recovery_env["client"], recovery_env["user"]
    AuthService._recovery_email_sink = None
    with patch.object(
        EmailNotificationAdapter,
        "send_notification",
        side_effect=RuntimeError("SMTP unreachable"),
    ):
        r_known = c.post("/api/v1/auth/forgot-password", json={"email": user.email})
        r_unknown = c.post("/api/v1/auth/forgot-password", json={"email": "nobody@nexus.test"})
    assert r_known.status_code == 202
    assert r_unknown.status_code == 202
    assert r_known.json() == r_unknown.json()


def test_optional_auth_enforces_token_version_and_malformed_legacy_tokens(recovery_env):
    db, outbox, user, old_token = (
        recovery_env["db"],
        recovery_env["outbox"],
        recovery_env["user"],
        recovery_env["old_token"],
    )
    # Anonymous access preserved
    assert get_optional_current_user(bearer_creds=None, db=db) is None

    # Legacy JWT without `tv` claim works while token_version == 0
    legacy_payload = {
        "sub": user.id,
        "email": user.email,
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(minutes=15),
        "iss": "nexus-saas",
        "jti": str(uuid4()),
    }
    legacy_token = jwt.encode(
        legacy_payload, settings.AUTH_JWT_SECRET, algorithm=settings.AUTH_JWT_ALGORITHM
    )
    assert get_optional_current_user(
        bearer_creds=HTTPAuthorizationCredentials(scheme="Bearer", credentials=legacy_token),
        db=db,
    ).id == user.id

    # Malformed `tv` claim rejected with 401
    bad_tv_payload = {**legacy_payload, "tv": "not-an-int", "jti": str(uuid4())}
    bad_tv_token = jwt.encode(
        bad_tv_payload, settings.AUTH_JWT_SECRET, algorithm=settings.AUTH_JWT_ALGORITHM
    )
    with pytest.raises(HTTPException) as bad_exc:
        get_optional_current_user(
            bearer_creds=HTTPAuthorizationCredentials(scheme="Bearer", credentials=bad_tv_token),
            db=db,
        )
    assert bad_exc.value.status_code == 401

    # Boolean `tv` claim rejected with 401
    bool_tv_payload = {**legacy_payload, "tv": True, "jti": str(uuid4())}
    bool_tv_token = jwt.encode(
        bool_tv_payload, settings.AUTH_JWT_SECRET, algorithm=settings.AUTH_JWT_ALGORITHM
    )
    with pytest.raises(HTTPException) as bool_exc:
        get_optional_current_user(
            bearer_creds=HTTPAuthorizationCredentials(scheme="Bearer", credentials=bool_tv_token),
            db=db,
        )
    assert bool_exc.value.status_code == 401

    # After password reset, both old_token and legacy_token rejected by get_optional_current_user
    AuthService.request_password_reset(db=db, email=user.email, ip_address="127.0.0.1")
    raw_token = _extract_token(outbox[0]["reset_url"])
    AuthService.confirm_password_reset(
        db=db, raw_token=raw_token, new_password="ResetPassword!999", ip_address="127.0.0.1"
    )
    for stale in (old_token, legacy_token):
        with pytest.raises(HTTPException) as stale_exc:
            get_optional_current_user(
                bearer_creds=HTTPAuthorizationCredentials(scheme="Bearer", credentials=stale),
                db=db,
            )
        assert stale_exc.value.status_code == 401


def test_weak_passwords_rejected_by_reset_endpoint(recovery_env):
    c, outbox, user = recovery_env["client"], recovery_env["outbox"], recovery_env["user"]
    assert c.post("/api/v1/auth/forgot-password", json={"email": user.email}).status_code == 202
    raw_token = _extract_token(outbox[0]["reset_url"])

    # Too short (< 8) -> 422
    assert c.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "short"},
    ).status_code == 422
    # Whitespace-only -> 400
    assert c.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "        "},
    ).status_code == 400


def test_concurrent_reset_token_reuse_only_one_succeeds(recovery_env):
    c, outbox, user = recovery_env["client"], recovery_env["outbox"], recovery_env["user"]
    assert c.post("/api/v1/auth/forgot-password", json={"email": user.email}).status_code == 202
    raw_token = _extract_token(outbox[0]["reset_url"])

    def _attempt(pw: str) -> int:
        return c.post(
            "/api/v1/auth/reset-password",
            json={"token": raw_token, "new_password": pw},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_attempt, f"ConcurrentPass!{i}23") for i in range(2)]
        codes = sorted(f.result() for f in futures)
    assert codes == [200, 400]


def test_password_reset_email_uses_dedicated_nexus_template():
    from app.analytics.pulse.notifications.base import NotificationPayload
    from app.analytics.pulse.notifications.email import EmailNotificationAdapter

    adapter = EmailNotificationAdapter(from_email="no-reply@nexus.internal")
    payload = NotificationPayload(
        report_id="pwd_reset_test",
        business_id="account_recovery",
        business_name="NEXUS",
        report_title="Password Reset Request",
        period_label="Expires in 30 minutes",
        messaging_summary="Reset your password.",
        executive_summary="Reset link.",
        report_url='http://127.0.0.1:3001/reset-password?token=abc&x="1"',
        recipient_name="NEXUS User",
        recipient_destination="wp38b@nexus.test",
        metadata={"purpose": "password_reset"},
    )
    html_body = adapter._render_password_reset_html(payload)
    text_body = adapter._render_password_reset_text(payload)

    assert "NEXUS Account Security" in html_body
    assert "Reset Password" in html_body
    assert "expires in 30 minutes" in html_body.lower()
    assert "NEXUS Pulse" not in html_body
    assert "Executive Report" not in html_body
    assert "&amp;x=&quot;1&quot;" in html_body
    assert "Reset your NEXUS password" in text_body
    assert "NEXUS Pulse" not in text_body

    # Pulse emails retain existing template
    from dataclasses import replace

    pulse_payload = replace(payload, metadata={})
    pulse_html = adapter._render_html_template(pulse_payload)
    assert "NEXUS PULSE" in pulse_html
    assert "Open Interactive Executive Report" in pulse_html
