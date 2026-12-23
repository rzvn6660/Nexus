"""WP-1 Playwright Browser E2E Suite covering Auth, AR, AP, Accruals, Tax/FX, Period Close, Retention, and Pulse."""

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
def test_wp1_full_browser_e2e_workflows() -> None:
    tag = uuid4().hex[:8]
    email = f"e2e_owner_{tag}@nexus.test"
    pw = "NexusE2E!2026"

    # 1. Seed controlled E2E tenant via real /api/v1/auth/signup + initialize COA & customer/period via API
    with httpx.Client(base_url=BACKEND_URL, timeout=15.0) as api:
        # Unauthenticated check
        assert api.get("/api/v1/finance/nonexistent/invoices").status_code == 401

        signup = api.post(
            "/api/v1/auth/signup",
            json={
                "email": email,
                "password": pw,
                "full_name": f"E2E Owner {tag}",
                "organization_name": f"E2E Org {tag}",
                "business_name": f"E2E Biz {tag}",
            },
        )
        assert signup.status_code == 201, signup.text
        token = signup.json()["access_token"]
        biz_id = signup.json()["business"]["id"]
        headers = {"Authorization": f"Bearer {token}", "X-Business-ID": biz_id}

        coa_init = api.post(
            f"/api/v1/finance/{biz_id}/legacy-cutover/initialize-coa",
            json={"currency": "USD", "cutover_date": "2026-12-01"},
            headers=headers,
        )
        assert coa_init.status_code in (200, 201), coa_init.text

        # Seed 1 customer via DB helper if running locally/CI with DATABASE_URL (COA init already creates 2026-12 period)
        db_url = os.getenv("DATABASE_URL", "")
        if db_url:
            from datetime import date

            from app.models.customer import Customer
            from sqlalchemy import create_engine
            from sqlalchemy.orm import sessionmaker

            eng = create_engine(db_url)
            SessionLocal = sessionmaker(bind=eng)
            with SessionLocal() as db:
                db.add(
                    Customer(
                        business_id=biz_id,
                        customer_code=f"CUST-{tag[:4]}",
                        name=f"Acme E2E {tag[:4]}",
                        email=f"cust_{tag}@e2e.test",
                        city="Dubai",
                        customer_segment="B2B",
                        acquisition_date=date(2026, 1, 1),
                    )
                )
                db.commit()
            eng.dispose()

    console_errors: list[str] = []
    failed_5xx: list[str] = []

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("response", lambda res: failed_5xx.append(f"{res.status} {res.url}") if res.status >= 500 else None)

        # 1. Authentication via UI (/login)
        page.goto(f"{FRONTEND_URL}/login", wait_until="networkidle")
        page.locator("input[type='email']").first.fill(email)
        page.locator("input[type='password']").first.fill(pw)
        with page.expect_response(lambda res: "/api/v1/auth/login" in res.url, timeout=15000) as login_resp:
            page.locator("button[type='submit']").first.click()
        assert login_resp.value.status == 200, f"Login failed: {login_resp.value.status}"
        page.wait_for_load_state("networkidle")

        # 2. Finance -> AR (Searchable Customer & Invoice selectors)
        page.goto(f"{FRONTEND_URL}/finance", wait_until="networkidle")
        page.get_by_test_id("finance-category-daily_operations").click()
        assert page.get_by_test_id("finance-tab-invoices").inner_text().strip() == "Invoices"
        receivables_tab = page.get_by_test_id("finance-tab-receivables")
        assert receivables_tab.inner_text().strip() == "AR Aging & Statements"
        receivables_tab.click()
        cust_sel = page.get_by_test_id("selector-customer")
        cust_sel.wait_for(state="visible", timeout=10000)
        cust_sel.click()
        page.get_by_label("Search Customer selector").fill("Acme")
        page.get_by_text(f"CUST-{tag[:4]}", exact=False).first.click()
        page.get_by_placeholder("Invoice #").fill(f"INV-E2E-{tag[:4]}")
        page.get_by_role("button", name="Create Draft Invoice").click()
        page.get_by_text(f"INV-E2E-{tag[:4]}", exact=False).first.wait_for(state="visible", timeout=10000)

        # 3. AP (Searchable Supplier & Vendor Bill selectors)
        page.get_by_test_id("finance-tab-payables").click()
        sup_sel = page.get_by_test_id("selector-supplier")
        sup_sel.wait_for(state="visible", timeout=10000)
        page.get_by_placeholder("Supplier Name").fill(f"Sup E2E {tag[:4]}")
        page.get_by_role("button", name="Add Supplier").click()
        page.get_by_text("Create Supplier completed", exact=False).first.wait_for(state="visible", timeout=10000)

        # 4. Accruals (Searchable P&L & BS Account selectors)
        accruals_tab = page.get_by_test_id("finance-tab-accruals")
        assert accruals_tab.inner_text().strip() == "Expense Accruals"
        accruals_tab.click()
        page.get_by_test_id("selector-accrual-pl-account").wait_for(state="visible", timeout=10000)
        page.get_by_test_id("selector-accrual-bs-account").wait_for(state="visible", timeout=10000)

        # 5. Tax & FX (verify controls visible, zero activation)
        page.get_by_test_id("finance-category-setup_foundation").click()
        page.get_by_test_id("finance-tab-tax_fx").click()

        # 6. Period Close
        page.get_by_test_id("finance-category-close_reporting").click()
        page.get_by_test_id("finance-tab-periods").click()
        page.get_by_text("2026-12", exact=False).first.wait_for(state="visible", timeout=10000)

        # 7. Retention & 8. Pulse
        page.goto(f"{FRONTEND_URL}/retention", wait_until="networkidle")
        page.goto(f"{FRONTEND_URL}/pulse", wait_until="networkidle")

        browser.close()

    assert console_errors == [], f"Unexpected browser console errors: {console_errors}"
    assert failed_5xx == [], f"Unexpected HTTP 5xx responses: {failed_5xx}"
