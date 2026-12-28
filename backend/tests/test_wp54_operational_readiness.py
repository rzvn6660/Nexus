"""WP-54: Enterprise Operational Readiness Tests.

Covers:
1. Local backup operational summary (`summarize_local_backup_ops`) — honest
   `offsite_verified=False`, `worm_verified=False`, never reads keys/dumps.
2. Notification outbox status summary (`GET /api/v1/notifications/{b}/outbox/summary`)
   with SQL `GROUP BY`, `owner`/`admin` RBAC enforcement, `viewer` `403`, cross-tenant `403`,
   and truthful `EMAIL_NOT_CONFIGURED` / `DEAD_LETTER` / `FAILED` counts.
3. End-to-end synthetic operational check confirming zero `JournalEntry` postings.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.core.auth import AuthService
from app.core.backup_destination import summarize_local_backup_ops
from app.core.database import get_db
from app.main import app
from app.models.finance.journal import JournalEntry
from app.models.notifications import NotificationOutbox
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.notification_service import NotificationService
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session


def test_54_summarize_local_backup_ops_empty_and_populated(tmp_path: Path) -> None:
    empty = summarize_local_backup_ops(tmp_path / "missing")
    assert empty["local_status"] == "NOT_CONFIGURED"
    assert empty["backup_count"] == 0
    assert empty["offsite_verified"] is False
    assert empty["worm_verified"] is False

    sub = tmp_path / "wp54"
    sub.mkdir()
    (sub / "bk_old.manifest.json").write_text(
        json.dumps({
            "backup_id": "bk_old",
            "created_at_utc": "2026-12-26T10:00:00+00:00",
            "source_revision": "055_inventory_cost_semantics_and_indexes",
            "retention_locked": False,
        }),
        encoding="utf-8",
    )
    (sub / "bk_new.manifest.json").write_text(
        json.dumps({
            "backup_id": "bk_new",
            "created_at_utc": "2026-12-27T15:01:53+00:00",
            "source_revision": "056_tenant_rls_policies",
            "retention_locked": True,
        }),
        encoding="utf-8",
    )
    (sub / "corrupt.manifest.json").write_text("{not-valid-json", encoding="utf-8")
    res = summarize_local_backup_ops(tmp_path)
    assert res["local_status"] == "HEALTHY"
    assert res["backup_count"] == 2
    assert res["last_backup_id"] == "bk_new"
    assert res["source_revision"] == "056_tenant_rls_policies"
    assert res["retention_locked_count"] == 1
    assert res["offsite_verified"] is False
    assert res["worm_verified"] is False
    assert res["restore_verified"] is False
    assert "_path" not in res
    assert str(tmp_path) not in json.dumps(res)


def test_54f2_backup_ops_empty_inaccessible_and_infra_wiring(tmp_path: Path, monkeypatch) -> None:
    empty_dir = tmp_path / "empty_backups"
    empty_dir.mkdir()
    empty_res = summarize_local_backup_ops(empty_dir)
    assert empty_res["local_status"] == "EMPTY"
    assert empty_res["backup_count"] == 0
    assert empty_res["restore_verified"] is False

    def _raise_perm(self, pattern):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "rglob", _raise_perm)
    inacc = summarize_local_backup_ops(empty_dir)
    assert inacc["local_status"] == "INACCESSIBLE"
    assert inacc["backup_count"] == 0
    assert inacc["offsite_verified"] is False
    assert inacc["worm_verified"] is False
    assert inacc["restore_verified"] is False

    root = Path(__file__).resolve().parents[2]
    nginx_cfg = (root / "infra" / "docker" / "nginx.conf").read_text(encoding="utf-8")
    for loc in ("location /docs", "location /redoc", "location /openapi.json"):
        assert loc in nginx_cfg, f"Missing nginx proxy location: {loc}"
    compose_cfg = (root / "infra" / "staging" / "docker-compose.staging.yml").read_text(encoding="utf-8")
    assert "BACKUP_ROOT=/app/backups" in compose_cfg
    assert "../../backups:/app/backups:ro" in compose_cfg


def test_54b_health_operations_backup_destination_truthful(db_session: Session) -> None:
    org = Organization(id="org_wp54h", name="WP54H Org", slug="org-wp54h", status="active")
    user = UserIdentity(id="u_54h_owner", email="owner@wp54h.test", full_name="Owner 54H", password_hash="x", is_active=True, is_verified=True)
    db_session.add_all([org, user])
    db_session.flush()
    db_session.add(OrganizationMembership(organization_id=org.id, user_id=user.id, role="owner"))
    db_session.commit()

    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/health/operations").status_code == 401
            tok = AuthService.create_access_token(user_id=user.id, email=user.email, organization_id=org.id)
            resp = client.get("/api/v1/health/operations", headers={"Authorization": f"Bearer {tok}"})
            assert resp.status_code == 200, resp.text
            payload = resp.json()
            bd = payload["subsystems"]["backup_destination"]
            assert bd["offsite_verified"] is False
            assert bd["worm_verified"] is False
            assert "local_status" in bd
            assert "backup_count" in bd
            assert "encryption_key" not in json.dumps(bd).lower()
            assert "_path" not in json.dumps(bd)
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_54_notification_outbox_summary_rbac_and_counts(db_session: Session) -> None:
    org = Organization(id="org_wp54", name="WP54 Org", slug="org-wp54", status="active")
    org_b = Organization(id="org_wp54_b", name="WP54 Other", slug="org-wp54-b", status="active")
    db_session.add_all([org, org_b])
    db_session.flush()
    biz = Business(id="biz_wp54", organization_id=org.id, name="WP54 Biz", currency="AED", status="active")
    biz_empty = Business(id="biz_wp54_empty", organization_id=org.id, name="WP54 Empty", currency="AED", status="active")
    owner = UserIdentity(id="u_54_owner", email="owner@wp54.test", full_name="Owner 54", password_hash="x", is_active=True, is_verified=True)
    admin = UserIdentity(id="u_54_admin", email="admin@wp54.test", full_name="Admin 54", password_hash="x", is_active=True, is_verified=True)
    viewer = UserIdentity(id="u_54_viewer", email="viewer@wp54.test", full_name="Viewer 54", password_hash="x", is_active=True, is_verified=True)
    other = UserIdentity(id="u_54_other", email="other@wp54.test", full_name="Other 54", password_hash="x", is_active=True, is_verified=True)
    db_session.add_all([biz, biz_empty, owner, admin, viewer, other])
    db_session.flush()
    db_session.add_all([
        OrganizationMembership(organization_id=org.id, user_id=owner.id, role="owner"),
        OrganizationMembership(organization_id=org.id, user_id=admin.id, role="admin"),
        OrganizationMembership(organization_id=org.id, user_id=viewer.id, role="viewer"),
        OrganizationMembership(organization_id=org_b.id, user_id=other.id, role="owner"),
    ])
    db_session.flush()

    NotificationService.enqueue(
        db_session, organization_id=org.id, business_id=biz.id,
        dedup_key="wp54-q", event_type="TEST_Q", subject="Queued", body_text="Body",
        channel="IN_APP", recipient_user_id=owner.id,
    )
    n_fail, _ = NotificationService.enqueue(
        db_session, organization_id=org.id, business_id=biz.id,
        dedup_key="wp54-dl", event_type="TEST_DL", subject="Dead", body_text="Body",
        channel="IN_APP", recipient_user_id=owner.id,
    )
    n_fail.status = "DEAD_LETTER"
    n_mail, _ = NotificationService.enqueue(
        db_session, organization_id=org.id, business_id=biz.id,
        dedup_key="wp54-mail", event_type="TEST_MAIL", subject="Email", body_text="Body",
        channel="EMAIL", recipient_email="dest@wp54.test",
    )
    n_mail.status = "NOT_CONFIGURED"
    db_session.commit()

    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            tok_owner = AuthService.create_access_token(user_id=owner.id, email=owner.email, organization_id=org.id)
            tok_admin = AuthService.create_access_token(user_id=admin.id, email=admin.email, organization_id=org.id)
            tok_viewer = AuthService.create_access_token(user_id=viewer.id, email=viewer.email, organization_id=org.id)
            tok_other = AuthService.create_access_token(user_id=other.id, email=other.email, organization_id=org_b.id)

            # Unauthenticated / viewer / cross-tenant denied
            assert client.get(f"/api/v1/notifications/{biz.id}/outbox/summary").status_code == 401
            assert client.get(f"/api/v1/notifications/{biz.id}/outbox/summary", headers={"Authorization": f"Bearer {tok_viewer}"}).status_code == 403
            assert client.get(f"/api/v1/notifications/{biz.id}/outbox/summary", headers={"Authorization": f"Bearer {tok_other}"}).status_code == 403

            # Owner and Admin receive exact SQL GROUP BY summary
            for tok in (tok_owner, tok_admin):
                resp = client.get(f"/api/v1/notifications/{biz.id}/outbox/summary", headers={"Authorization": f"Bearer {tok}"})
                assert resp.status_code == 200, resp.text
                data = resp.json()
                assert data["total"] == 3
                assert data["attention_required"] == 1
                assert data["counts"]["QUEUED"] == 1
                assert data["counts"]["DEAD_LETTER"] == 1
                assert data["counts"]["NOT_CONFIGURED"] == 1
                assert data["counts"]["SENT"] == 0

            # Empty business returns all six states initialized to zero
            empty_resp = client.get(f"/api/v1/notifications/{biz_empty.id}/outbox/summary", headers={"Authorization": f"Bearer {tok_owner}"})
            assert empty_resp.status_code == 200, empty_resp.text
            empty_data = empty_resp.json()
            assert empty_data["total"] == 0
            assert empty_data["attention_required"] == 0
            assert set(empty_data["counts"].keys()) == {"QUEUED", "PROCESSING", "SENT", "FAILED", "DEAD_LETTER", "NOT_CONFIGURED"}
            assert all(v == 0 for v in empty_data["counts"].values())

            # Confirm zero JournalEntry rows created
            je_cnt = db_session.execute(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == biz.id)).scalar_one()
            assert je_cnt == 0
    finally:
        app.dependency_overrides.pop(get_db, None)
        assert db_session.execute(select(func.count(NotificationOutbox.id)).where(NotificationOutbox.business_id == biz.id)).scalar_one() == 3
