"""WP-4D Playwright Browser E2E Suite for Persistent Payment Queues & Allocation."""

from __future__ import annotations

import os
from uuid import uuid4

import httpx
import pytest

FRONTEND_URL = os.getenv("E2E_FRONTEND_URL", "http://127.0.0.1:4173")
BACKEND_URL = os.getenv("E2E_BACKEND_URL", "http://127.0.0.1:8101")


def _is_e2e_server_running() -> bool:
    try:
        r_b = httpx.get(f"{BACKEND_URL}/api/v1/health/live", timeout=2.0)
        r_f = httpx.get(FRONTEND_URL, timeout=2.0)
        return r_b.status_code == 200 and r_f.status_code == 200
    except httpx.HTTPError:
        return False


@pytest.mark.skipif(
    not _is_e2e_server_running() and os.getenv("REQUIRE_PLAYWRIGHT_E2E", "").lower() not in ("1", "true"),
    reason="E2E frontend/backend servers not running (set E2E_FRONTEND_URL/E2E_BACKEND_URL or REQUIRE_PLAYWRIGHT_E2E=true).",
)
def test_wp4d_payment_queue_persistence_and_allocation_e2e() -> None:
    tag = uuid4().hex[:8]
    email = f"wp4d_owner_{tag}@nexus.test"
    pw = "NexusE2E!2026"

    with httpx.Client(base_url=BACKEND_URL, timeout=15.0) as api:
        signup = api.post(
            "/api/v1/auth/signup",
            json={
                "email": email,
                "password": pw,
                "full_name": f"WP4D Owner {tag}",
                "organization_name": f"WP4D Org {tag}",
                "business_name": f"WP4D Biz {tag}",
            },
        )
        assert signup.status_code == 201, signup.text
        token = signup.json()["access_token"]
        org_id = signup.json()["organization"]["id"]
        biz_id = signup.json()["business"]["id"]
        headers = {"Authorization": f"Bearer {token}", "X-Business-ID": biz_id}

        db_url = os.getenv("E2E_DATABASE_URL") or os.getenv("DATABASE_URL", "")
        if not db_url:
            pytest.skip("DATABASE_URL or E2E_DATABASE_URL required to provision dual-control checker.")

        checker_email = f"wp4d_checker_{tag}@nexus.test"
        checker_signup = api.post(
            "/api/v1/auth/signup",
            json={
                "email": checker_email,
                "password": pw,
                "full_name": f"WP4D Checker {tag}",
                "organization_name": f"WP4D CheckerOrg {tag}",
                "business_name": f"WP4D CheckerBiz {tag}",
            },
        )
        assert checker_signup.status_code == 201, checker_signup.text
        checker_user_id = checker_signup.json()["user"]["id"]
        checker_token = checker_signup.json()["access_token"]
        checker_headers = {"Authorization": f"Bearer {checker_token}", "X-Business-ID": biz_id}

        from app.models.tenant import OrganizationMembership
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        eng = create_engine(db_url)
        SessionLocal = sessionmaker(bind=eng)
        with SessionLocal() as db:
            db.add(OrganizationMembership(organization_id=org_id, user_id=checker_user_id, role="admin"))
            db.commit()
        eng.dispose()

        api.post(
            f"/api/v1/finance/{biz_id}/legacy-cutover/initialize-coa",
            json={"currency": "USD", "cutover_date": "2026-12-01"},
            headers=headers,
        )
        cust = api.post(
            f"/api/v1/finance/{biz_id}/customers",
            json={
                "customer_code": f"C4D-{tag[:4]}",
                "name": f"Queue Customer {tag[:4]}",
                "email": f"c4d_{tag[:4]}@nexus.test",
            },
            headers=headers,
        )
        assert cust.status_code == 201, cust.text
        inv = api.post(
            f"/api/v1/finance/{biz_id}/invoices",
            json={
                "customer_id": str(cust.json()["id"]),
                "invoice_number": f"INV-4D-{tag[:4]}",
                "invoice_date": "2026-12-01",
                "due_date": "2026-12-31",
                "lines": [{"description": "Service", "quantity": "1", "unit_price": "250.00"}],
            },
            headers=headers,
        )
        assert inv.status_code == 201, inv.text
        inv_id = inv.json()["id"]
        assert api.post(f"/api/v1/finance/{biz_id}/invoices/{inv_id}/issue", headers=headers).status_code == 403
        assert api.post(f"/api/v1/finance/{biz_id}/invoices/{inv_id}/issue", headers=checker_headers).status_code == 200

    console_errors: list[str] = []
    failed_5xx: list[str] = []

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("response", lambda res: failed_5xx.append(f"{res.status} {res.url}") if res.status >= 500 else None)

        page.goto(f"{FRONTEND_URL}/login", wait_until="networkidle")
        page.locator("input[type='email']").first.fill(email)
        page.locator("input[type='password']").first.fill(pw)
        with page.expect_response(lambda res: "/api/v1/auth/login" in res.url, timeout=15000) as login_resp:
            page.locator("button[type='submit']").first.click()
        assert login_resp.value.status == 200
        page.wait_for_load_state("networkidle")

        page.goto(f"{FRONTEND_URL}/finance?tab=receivables", wait_until="networkidle")
        page.get_by_test_id("payment-queue-panel-receivables").wait_for(state="visible", timeout=10000)
        page.get_by_test_id("alloc-total-receivables").fill("250.00")
        page.get_by_test_id(f"alloc-input-INV-4D-{tag[:4]}").fill("250.00")
        page.get_by_test_id("stage-allocation-btn-receivables").click()
        page.get_by_text("Staged 1 receipt draft(s)", exact=False).wait_for(state="visible", timeout=10000)

        # Reload browser and confirm queue entry persists
        page.reload(wait_until="networkidle")
        page.get_by_text(f"INV-4D-{tag[:4]}", exact=False).first.wait_for(state="visible", timeout=10000)
        page.get_by_text("DRAFT", exact=False).first.wait_for(state="visible", timeout=10000)

        browser.close()

    assert console_errors == [], f"Unexpected browser console errors: {console_errors}"
    assert failed_5xx == [], f"Unexpected HTTP 5xx responses: {failed_5xx}"
