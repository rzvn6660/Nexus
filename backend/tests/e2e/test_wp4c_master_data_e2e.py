"""WP-4C Playwright Browser E2E Suite for Customer & Product Master Management."""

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
def test_wp4c_customer_product_master_and_selector_e2e() -> None:
    tag = uuid4().hex[:8]
    email = f"wp4c_owner_{tag}@nexus.test"
    pw = "NexusE2E!2026"

    with httpx.Client(base_url=BACKEND_URL, timeout=15.0) as api:
        signup = api.post(
            "/api/v1/auth/signup",
            json={
                "email": email,
                "password": pw,
                "full_name": f"WP4C Owner {tag}",
                "organization_name": f"WP4C Org {tag}",
                "business_name": f"WP4C Biz {tag}",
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

        # Create Customer in Customers & Products tab
        page.goto(f"{FRONTEND_URL}/finance?tab=master_data", wait_until="networkidle")
        page.get_by_test_id("customer-code-input").fill(f"C4C-{tag[:4]}")
        page.get_by_test_id("customer-name-input").fill(f"Master Customer {tag[:4]}")
        page.get_by_test_id("customer-email-input").fill(f"c4c_{tag[:4]}@nexus.test")
        page.get_by_test_id("customer-save-btn").click()
        page.get_by_text(f"Master Customer {tag[:4]}", exact=False).first.wait_for(state="visible", timeout=10000)

        # Create Product/Service
        page.get_by_test_id("master-tab-products").click()
        page.get_by_test_id("product-sku-input").fill(f"SKU-{tag[:4]}")
        page.get_by_test_id("product-name-input").fill(f"Advisory {tag[:4]}")
        page.get_by_test_id("product-price-input").fill("950.00")
        page.get_by_test_id("product-save-btn").click()
        page.get_by_text(f"Advisory {tag[:4]}", exact=False).first.wait_for(state="visible", timeout=10000)

        # Verify newly created Customer appears in AR Aging & Statements selector
        page.get_by_test_id("finance-category-daily_operations").click()
        assert page.get_by_test_id("finance-tab-invoices").inner_text().strip() == "Invoices"
        receivables_tab = page.get_by_test_id("finance-tab-receivables")
        assert receivables_tab.inner_text().strip() == "AR Aging & Statements"
        receivables_tab.click()
        page.get_by_test_id("selector-customer").click()
        page.get_by_text(f"C4C-{tag[:4]}", exact=False).first.wait_for(state="visible", timeout=10000)

        browser.close()

    assert console_errors == [], f"Unexpected browser console errors: {console_errors}"
    assert failed_5xx == [], f"Unexpected HTTP 5xx responses: {failed_5xx}"
