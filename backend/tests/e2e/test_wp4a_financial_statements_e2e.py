"""WP-4A Playwright Browser E2E Suite for GL-Backed Financial Statements in Finance Brain."""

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
def test_wp4a_gl_financial_statements_browser_e2e() -> None:
    tag = uuid4().hex[:8]
    email = f"wp4a_owner_{tag}@nexus.test"
    pw = "NexusE2E!2026"

    with httpx.Client(base_url=BACKEND_URL, timeout=15.0) as api:
        signup = api.post(
            "/api/v1/auth/signup",
            json={
                "email": email,
                "password": pw,
                "full_name": f"WP4A Owner {tag}",
                "organization_name": f"WP4A Org {tag}",
                "business_name": f"WP4A Biz {tag}",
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

        checker_email = f"wp4a_checker_{tag}@nexus.test"
        checker_signup = api.post(
            "/api/v1/auth/signup",
            json={
                "email": checker_email,
                "password": pw,
                "full_name": f"WP4A Checker {tag}",
                "organization_name": f"WP4A CheckerOrg {tag}",
                "business_name": f"WP4A CheckerBiz {tag}",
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

        coa_init = api.post(
            f"/api/v1/finance/{biz_id}/legacy-cutover/initialize-coa",
            json={"currency": "USD", "cutover_date": "2026-12-01"},
            headers=headers,
        )
        assert coa_init.status_code in (200, 201), coa_init.text

        accounts_res = api.get(f"/api/v1/finance/{biz_id}/coa", headers=headers)
        assert accounts_res.status_code == 200, accounts_res.text
        by_code = {a["account_code"]: a["id"] for a in accounts_res.json()}

        je_create = api.post(
            f"/api/v1/finance/{biz_id}/journals",
            json={
                "entry_date": "2026-12-05",
                "accounting_date": "2026-12-05",
                "description": f"WP4A Cash Sale {tag}",
                "lines": [
                    {"account_id": by_code["1010"], "debit_amount": "1500.00", "credit_amount": "0.00"},
                    {"account_id": by_code["4010"], "debit_amount": "0.00", "credit_amount": "1500.00"},
                ],
            },
            headers=headers,
        )
        assert je_create.status_code == 201, je_create.text
        je_id = je_create.json()["id"]

        assert api.post(f"/api/v1/finance/{biz_id}/journals/{je_id}/post", headers=headers).status_code == 403
        je_post = api.post(f"/api/v1/finance/{biz_id}/journals/{je_id}/post", headers=checker_headers)
        assert je_post.status_code == 200, je_post.text

    console_errors: list[str] = []
    failed_5xx: list[str] = []

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("response", lambda res: failed_5xx.append(f"{res.status} {res.url}") if res.status >= 500 else None)

        # Login
        page.goto(f"{FRONTEND_URL}/login", wait_until="networkidle")
        page.locator("input[type='email']").first.fill(email)
        page.locator("input[type='password']").first.fill(pw)
        with page.expect_response(lambda res: "/api/v1/auth/login" in res.url, timeout=15000) as login_resp:
            page.locator("button[type='submit']").first.click()
        assert login_resp.value.status == 200
        page.wait_for_load_state("networkidle")

        # Open Financial Statements (GL)
        page.goto(f"{FRONTEND_URL}/finance?tab=financial_statements", wait_until="networkidle")
        page.get_by_test_id("gl-statements-workspace").wait_for(state="visible", timeout=10000)

        # 1. Income Statement
        page.get_by_test_id("gl-income-statement-panel").wait_for(state="visible", timeout=10000)
        page.get_by_text("1,500.00", exact=False).first.wait_for(state="visible", timeout=10000)

        # 2. Balance Sheet
        page.get_by_test_id("gl-report-tab-balance_sheet").click()
        page.get_by_test_id("gl-balance-sheet-panel").wait_for(state="visible", timeout=10000)
        page.get_by_text("Balanced (A = L + E)", exact=False).first.wait_for(state="visible", timeout=10000)

        # 3. Cash Flow Statement
        page.get_by_test_id("gl-report-tab-cash_flow").click()
        page.get_by_test_id("gl-cash-flow-panel").wait_for(state="visible", timeout=10000)
        page.get_by_text("Ending Cash Balance", exact=False).first.wait_for(state="visible", timeout=10000)

        # 4. Trial Balance
        page.get_by_test_id("gl-report-tab-trial_balance").click()
        page.get_by_test_id("gl-trial-balance-panel").wait_for(state="visible", timeout=10000)
        page.get_by_text("1010", exact=False).first.wait_for(state="visible", timeout=10000)
        page.get_by_text("4010", exact=False).first.wait_for(state="visible", timeout=10000)
        page.get_by_text("Balanced (DR = CR)", exact=False).first.wait_for(state="visible", timeout=10000)

        # Date filter + Refresh
        page.get_by_test_id("gl-filter-end-date").fill("2026-12-31")
        page.get_by_test_id("gl-statements-refresh").click()
        page.get_by_test_id("gl-trial-balance-panel").wait_for(state="visible", timeout=10000)

        # Clearing nexus_business_id and reloading re-hydrates the user's authorized business (never biz-pilot-001)
        page.evaluate("localStorage.removeItem('nexus_business_id')")
        page.goto(f"{FRONTEND_URL}/finance?tab=financial_statements", wait_until="networkidle")
        page.get_by_test_id("gl-statements-workspace").wait_for(state="visible", timeout=10000)
        assert page.evaluate("localStorage.getItem('nexus_business_id')") == biz_id

        browser.close()

    assert console_errors == [], f"Unexpected browser console errors: {console_errors}"
    assert failed_5xx == [], f"Unexpected HTTP 5xx responses: {failed_5xx}"
