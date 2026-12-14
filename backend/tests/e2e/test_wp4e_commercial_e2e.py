"""WP-4E Playwright Browser E2E Suite for Commercial & Purchasing Workflows."""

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
def test_wp4e_commercial_and_purchasing_workspace_e2e() -> None:
    tag = uuid4().hex[:8]
    email = f"wp4e_owner_{tag}@nexus.test"
    pw = "NexusE2E!2026"

    with httpx.Client(base_url=BACKEND_URL, timeout=15.0) as api:
        signup = api.post(
            "/api/v1/auth/signup",
            json={
                "email": email,
                "password": pw,
                "full_name": f"WP4E Owner {tag}",
                "organization_name": f"WP4E Org {tag}",
                "business_name": f"WP4E Biz {tag}",
            },
        )
        assert signup.status_code == 201, signup.text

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

        page.goto(f"{FRONTEND_URL}/finance?tab=commercial", wait_until="networkidle")
        page.get_by_test_id("commercial-workspace").wait_for(state="visible", timeout=10000)
        page.get_by_test_id("commercial-tab-purchasing").click()
        page.get_by_test_id("po-supplier-select").wait_for(state="visible", timeout=10000)
        page.get_by_test_id("commercial-tab-three_way_match").click()
        page.get_by_role("button", name="Run Three-Way Match").wait_for(state="visible", timeout=10000)

        browser.close()

    assert console_errors == [], f"Unexpected browser console errors: {console_errors}"
    assert failed_5xx == [], f"Unexpected HTTP 5xx responses: {failed_5xx}"
