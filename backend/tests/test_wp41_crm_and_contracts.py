"""WP-41 End-to-End Tests: CRM, Contacts, Leads, Pipeline, Contracts, Versioning, Approvals, Finance & BI."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from app.api.v1.endpoints import bi, crm
from app.core.config import settings
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalEntry
from app.models.finance.receivables import Invoice, InvoiceStatus
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


def _make_user(db: Session, email: str) -> UserIdentity:
    u = UserIdentity(
        id=str(uuid4()), email=email, full_name=email.split("@")[0], password_hash="x", is_active=True
    )
    db.add(u)
    db.flush()
    return u


def _make_tenant(db: Session, prefix: str) -> tuple[Organization, Business]:
    org = Organization(id=str(uuid4()), name=f"Org {prefix}", slug=f"{prefix}-{uuid4().hex[:6]}", status="active")
    db.add(org)
    db.flush()
    biz = Business(
        id=str(uuid4()),
        organization_id=org.id,
        name=f"Biz {prefix}",
        status="active",
        maker_checker_policy="STRICT_DUAL_CONTROL",
    )
    db.add(biz)
    db.flush()
    return org, biz


def _auth(user: UserIdentity) -> dict[str, str]:
    tok = AuthService.create_access_token(user_id=user.id, email=user.email, token_version=user.token_version)
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[dict[str, object], None, None]:
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Sess = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = Sess()

    org_a, biz_a = _make_tenant(db, "wp41a")
    org_b, biz_b = _make_tenant(db, "wp41b")
    owner_a = _make_user(db, "owner.a@wp41.test")
    checker_a = _make_user(db, "checker.a@wp41.test")
    viewer_a = _make_user(db, "viewer.a@wp41.test")
    member_a = _make_user(db, "member.a@wp41.test")
    owner_b = _make_user(db, "owner.b@wp41.test")
    for u, org, role in [
        (owner_a, org_a, "owner"),
        (checker_a, org_a, "admin"),
        (viewer_a, org_a, "viewer"),
        (member_a, org_a, "member"),
        (owner_b, org_b, "owner"),
    ]:
        db.add(OrganizationMembership(organization_id=org.id, user_id=u.id, role=role))

    # Existing finance customer & DRAFT invoice (synthetic only, zero GL postings)
    fc = Customer(
        business_id=biz_a.id,
        customer_code="FIN-C01",
        name="Synthetic Alpha Trading LLC",
        email="billing@alpha.test",
        city="Dubai",
        customer_segment="Corporate",
        acquisition_date=date(2026, 1, 1),
    )
    db.add(fc)
    db.flush()
    inv = Invoice(
        id=str(uuid4()),
        business_id=biz_a.id,
        customer_id=fc.id,
        invoice_number="INV-SYNTH-4101",
        invoice_date=date(2026, 2, 1),
        due_date=date(2026, 3, 3),
        status=InvoiceStatus.DRAFT.value,
        currency="AED",
        subtotal=Decimal("25000.0000"),
        tax_amount=Decimal("0.0000"),
        total_amount=Decimal("25000.0000"),
        amount_paid=Decimal("0.0000"),
        balance_due=Decimal("25000.0000"),
    )
    db.add(inv)
    db.commit()

    app = FastAPI()
    app.include_router(crm.router, prefix="/api/v1/crm")
    app.include_router(bi.router, prefix="/api/v1/bi")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db

    with TestClient(app) as client:
        yield {
            "db": db, "client": client, "biz_a": biz_a, "biz_b": biz_b,
            "owner_a": owner_a, "checker_a": checker_a, "viewer_a": viewer_a,
            "member_a": member_a, "owner_b": owner_b, "fc": fc, "inv": inv,
        }
    db.close()
    engine.dispose()


def test_full_crm_to_contract_to_invoice_and_bi_journey(env: dict[str, object]) -> None:
    client: TestClient = env["client"]  # type: ignore[assignment]
    db: Session = env["db"]  # type: ignore[assignment]
    biz_a: Business = env["biz_a"]  # type: ignore[assignment]
    owner_a: UserIdentity = env["owner_a"]  # type: ignore[assignment]
    checker_a: UserIdentity = env["checker_a"]  # type: ignore[assignment]
    viewer_a: UserIdentity = env["viewer_a"]  # type: ignore[assignment]
    member_a: UserIdentity = env["member_a"]  # type: ignore[assignment]
    owner_b: UserIdentity = env["owner_b"]  # type: ignore[assignment]
    fc: Customer = env["fc"]  # type: ignore[assignment]
    inv: Invoice = env["inv"]  # type: ignore[assignment]

    # 1. Auth & RBAC denials
    assert client.get(f"/api/v1/crm/{biz_a.id}/customers").status_code == 401
    for ro in (viewer_a, member_a):
        assert client.post(
            f"/api/v1/crm/{biz_a.id}/leads", headers=_auth(ro),
            json={"lead_code": "L-NO", "company_name": "No", "contact_name": "No"},
        ).status_code == 403
        assert client.get(f"/api/v1/crm/{biz_a.id}/customers", headers=_auth(ro)).status_code == 200

    # 2. Lead -> Qualify -> Convert -> Customer + Primary Contact + Opportunity
    ld = client.post(
        f"/api/v1/crm/{biz_a.id}/leads", headers=_auth(owner_a),
        json={
            "lead_code": "LD-4101", "company_name": "=Alpha Trading LLC",
            "contact_name": "Sara Khan", "email": "sara@alpha.test",
            "source": "REFERRAL", "estimated_value": "100000.00", "currency": "AED",
        },
    )
    assert ld.status_code == 201, ld.text
    lead_id = ld.json()["id"]

    # Cannot convert before qualifying
    assert client.post(
        f"/api/v1/crm/{biz_a.id}/leads/{lead_id}/convert", headers=_auth(owner_a),
        json={"customer_code": "CUST-4101"},
    ).status_code == 400

    assert client.post(
        f"/api/v1/crm/{biz_a.id}/leads/{lead_id}/status", headers=_auth(owner_a),
        json={"status": "QUALIFIED"},
    ).status_code == 200

    conv = client.post(
        f"/api/v1/crm/{biz_a.id}/leads/{lead_id}/convert", headers=_auth(owner_a),
        json={"customer_code": "CUST-4101", "create_opportunity": True, "probability_pct": "50.00"},
    )
    assert conv.status_code == 200, conv.text
    cust_id = conv.json()["customer"]["id"]
    opp_id = conv.json()["opportunity"]["id"]
    assert Decimal(conv.json()["opportunity"]["weighted_value"]) == Decimal("50000.0000")

    # Cross-tenant denied
    assert client.get(f"/api/v1/crm/{biz_a.id}/customers/{cust_id}", headers=_auth(owner_b)).status_code == 403

    # Duplicate customer rejected (409)
    dup = client.post(
        f"/api/v1/crm/{biz_a.id}/customers", headers=_auth(owner_a),
        json={"customer_code": "CUST-4101", "legal_name": "Other Name"},
    )
    assert dup.status_code == 409

    # Primary contact switching clears old primary
    c2 = client.post(
        f"/api/v1/crm/{biz_a.id}/customers/{cust_id}/contacts", headers=_auth(owner_a),
        json={"full_name": "Omar Ali", "contact_role": "DECISION_MAKER", "email": "omar@alpha.test", "is_primary": True},
    )
    assert c2.status_code == 201
    cust_after = client.get(f"/api/v1/crm/{biz_a.id}/customers/{cust_id}", headers=_auth(viewer_a)).json()
    assert sum(1 for c in cust_after["contacts"] if c["is_primary"]) == 1

    # Link existing finance customer
    lk = client.post(
        f"/api/v1/crm/{biz_a.id}/customers/{cust_id}/link-finance", headers=_auth(owner_a),
        json={"finance_customer_id": fc.id},
    )
    assert lk.status_code == 200
    assert lk.json()["finance_customer_id"] == fc.id

    # 3. Opportunity progression (open -> proposal -> won)
    assert client.post(
        f"/api/v1/crm/{biz_a.id}/opportunities/{opp_id}/stage", headers=_auth(owner_a),
        json={"stage": "PROPOSAL", "probability_pct": "70.00"},
    ).status_code == 200

    # Create a second open opportunity so BI forecasts stay visible after first is won
    opp2 = client.post(
        f"/api/v1/crm/{biz_a.id}/opportunities", headers=_auth(owner_a),
        json={
            "opportunity_code": "OPP-4102", "title": "Expansion Forecast",
            "customer_id": cust_id, "expected_value": "80000.00", "currency": "AED",
            "probability_pct": "25.00", "expected_close_date": (datetime.now(UTC).date() + timedelta(days=45)).isoformat(),
        },
    ).json()
    assert Decimal(opp2["weighted_value"]) == Decimal("20000.0000")

    # Closing as LOST requires reason
    assert client.post(
        f"/api/v1/crm/{biz_a.id}/opportunities/{opp_id}/stage", headers=_auth(owner_a),
        json={"stage": "LOST"},
    ).status_code == 400
    assert client.post(
        f"/api/v1/crm/{biz_a.id}/opportunities/{opp_id}/stage", headers=_auth(owner_a),
        json={"stage": "WON"},
    ).status_code == 200
    # Terminal WON cannot reopen
    assert client.post(
        f"/api/v1/crm/{biz_a.id}/opportunities/{opp_id}/stage", headers=_auth(owner_a),
        json={"stage": "NEGOTIATION"},
    ).status_code == 400

    # 4. Contract type + Contract lifecycle + Maker/Checker + Immutable Versioning
    ct = client.post(
        f"/api/v1/crm/{biz_a.id}/contract-types", headers=_auth(owner_a),
        json={"code": "MSA", "name": "Master Services Agreement", "default_notice_days": 30},
    ).json()
    start_d = datetime.now(UTC).date()
    end_d = start_d + timedelta(days=60)
    cr = client.post(
        f"/api/v1/crm/{biz_a.id}/contracts", headers=_auth(owner_a),
        json={
            "contract_number": "CT-4101", "title": "Annual Supply Agreement",
            "contract_type_id": ct["id"], "customer_id": cust_id, "opportunity_id": opp_id,
            "contract_value": "100000.00", "currency": "AED",
            "start_date": start_d.isoformat(), "end_date": end_d.isoformat(),
            "notice_period_days": 30, "auto_renew": True,
        },
    )
    assert cr.status_code == 201, cr.text
    cid = cr.json()["id"]

    # Premature activation blocked
    assert client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/activate", headers=_auth(checker_a)).status_code == 400

    assert client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/review", headers=_auth(owner_a)).status_code == 200
    assert client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/submit", headers=_auth(owner_a)).status_code == 200

    # Maker cannot self-approve
    assert client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/approve", headers=_auth(owner_a)).status_code == 403

    # Reject returns to DRAFT
    assert client.post(
        f"/api/v1/crm/{biz_a.id}/contracts/{cid}/reject", headers=_auth(checker_a),
        json={"reason": "Clarify SLA credits"},
    ).status_code == 200
    assert client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/submit", headers=_auth(owner_a)).status_code == 200

    # Checker approves v1 & activates
    app_v1 = client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/approve", headers=_auth(checker_a))
    assert app_v1.status_code == 200
    assert app_v1.json()["approved_version_number"] == 1
    assert client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/activate", headers=_auth(checker_a)).status_code == 200

    # Silent PATCH overwrite blocked on ACTIVE contract
    assert client.patch(
        f"/api/v1/crm/{biz_a.id}/contracts/{cid}", headers=_auth(owner_a),
        json={"contract_value": "999999.00"},
    ).status_code == 400

    # Revise creates v2 DRAFT preserving v1 APPROVED
    rev = client.post(
        f"/api/v1/crm/{biz_a.id}/contracts/{cid}/revise", headers=_auth(owner_a),
        json={"contract_value": "120000.00", "change_summary": "Add phase 2 scope"},
    )
    assert rev.status_code == 200
    assert rev.json()["current_version_number"] == 2
    assert rev.json()["approved_version_number"] == 1
    assert client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/submit", headers=_auth(owner_a)).status_code == 200
    app_v2 = client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/approve", headers=_auth(checker_a))
    assert app_v2.status_code == 200
    vers = {v["version_number"]: v for v in app_v2.json()["versions"]}
    assert vers[1]["status"] == "SUPERSEDED" and Decimal(vers[1]["contract_value"]) == Decimal("100000.0000")
    assert vers[2]["status"] == "APPROVED" and Decimal(vers[2]["contract_value"]) == Decimal("120000.0000")
    assert client.post(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/activate", headers=_auth(checker_a)).status_code == 200

    # 5. Secure document upload & download (disallowed ext rejected, traversal sanitized)
    assert client.post(
        f"/api/v1/crm/{biz_a.id}/contracts/{cid}/documents", headers=_auth(owner_a),
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
    ).status_code == 400
    up = client.post(
        f"/api/v1/crm/{biz_a.id}/contracts/{cid}/documents", headers=_auth(owner_a),
        files={"file": ("../../signed_msa.pdf", b"%PDF-1.4 synthetic", "application/pdf")},
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    dl = client.get(f"/api/v1/crm/{biz_a.id}/contracts/{cid}/documents/{doc_id}", headers=_auth(viewer_a))
    assert dl.status_code == 200
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert dl.content == b"%PDF-1.4 synthetic"

    # 6. Billing milestone -> Link existing Finance invoice (no auto-posting!)
    ms = client.post(
        f"/api/v1/crm/{biz_a.id}/contracts/{cid}/milestones", headers=_auth(owner_a),
        json={"milestone_code": "MS-01", "title": "Mobilization", "due_date": start_d.isoformat(), "amount": "25000.00"},
    ).json()
    linked = client.post(
        f"/api/v1/crm/{biz_a.id}/contracts/{cid}/milestones/{ms['id']}/link-invoice", headers=_auth(owner_a),
        json={"invoice_id": inv.id},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["linked_invoice_number"] == "INV-SYNTH-4101"

    # 7. BI integration (both /crm and /bi endpoints) & formula-safe CSV export
    bi_crm = client.get(f"/api/v1/crm/{biz_a.id}/bi/summary", headers=_auth(viewer_a)).json()
    bi_main = client.get(f"/api/v1/bi/{biz_a.id}/crm-contracts", headers=_auth(viewer_a)).json()
    assert bi_crm == bi_main
    assert "NOT recognized revenue" in bi_crm["revenue_distinction_note"]
    assert Decimal(bi_crm["pipeline_by_currency"][0]["weighted_forecast_value"]) == Decimal("20000.0000")
    assert Decimal(bi_crm["contracts_by_currency"][0]["active_contract_value"]) == Decimal("120000.0000")
    assert Decimal(bi_crm["contracts_by_currency"][0]["linked_invoice_total"]) == Decimal("25000.0000")
    assert bi_crm["renewals_due_90d"] == 1
    assert bi_crm["linked_milestones_count"] == 1

    # Formula-injection neutralized in CSV export
    csv_res = client.get(f"/api/v1/crm/{biz_a.id}/customers/export", headers=_auth(viewer_a))
    assert csv_res.status_code == 200
    assert "'=Alpha Trading LLC" in csv_res.text

    # 8. Renewal + Expiry sweep
    ren = client.post(
        f"/api/v1/crm/{biz_a.id}/contracts/{cid}/renew", headers=_auth(owner_a),
        json={
            "new_contract_number": "CT-4102-REN",
            "new_start_date": (end_d + timedelta(days=1)).isoformat(),
            "new_end_date": (end_d + timedelta(days=365)).isoformat(),
            "new_contract_value": "130000.00",
        },
    )
    assert ren.status_code == 201
    assert ren.json()["renewed_from_contract_id"] == cid

    # 9. Zero GL journal entries created across entire CRM/Contract journey!
    assert db.execute(select(JournalEntry)).scalars().all() == []
    # Audit events logged
    cats = set(
        db.execute(
            select(FinancialAuditEvent.event_category).where(FinancialAuditEvent.business_id == biz_a.id)
        ).scalars().all()
    )
    assert {
        "CRM_LEAD_CONVERTED",
        "CRM_FINANCE_LINK",
        "CONTRACT_APPROVED",
        "CONTRACT_REVISED",
        "CONTRACT_ACTIVATED",
        "CONTRACT_DOCUMENT_UPLOADED",
        "CONTRACT_INVOICE_LINKED",
        "CONTRACT_RENEWED",
        "CRM_EXPORT",
    }.issubset(cats)
