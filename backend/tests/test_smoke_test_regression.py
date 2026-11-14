"""Regression tests for scripts/smoke_test.py.

Validates:
1. Consistent resolution of configured database URLs (DATABASE_URL / TEST_DATABASE_URL).
2. Live/CI environment detection flags.
3. Strict failure on degraded database status when require_healthy is set or in CI.
4. Preserved development fallback allowing degraded status when offline/dev mode.
"""

import os
from unittest.mock import MagicMock, patch
import pytest

import scripts.smoke_test as smoke_test


def test_resolve_configured_database_url_precedence():
    """Verify TEST_DATABASE_URL takes precedence over DATABASE_URL."""
    with patch.dict(os.environ, {}, clear=True):
        assert smoke_test.resolve_configured_database_url() is None

    with patch.dict(os.environ, {"DATABASE_URL": "postgresql://main_user:pass@localhost:5432/main_db"}, clear=True):
        assert smoke_test.resolve_configured_database_url() == "postgresql://main_user:pass@localhost:5432/main_db"

    with patch.dict(
        os.environ,
        {
            "DATABASE_URL": "postgresql://main_user:pass@localhost:5432/main_db",
            "TEST_DATABASE_URL": "postgresql://test_user:pass@localhost:5439/test_db",
        },
        clear=True,
    ):
        assert smoke_test.resolve_configured_database_url() == "postgresql://test_user:pass@localhost:5439/test_db"


@pytest.mark.parametrize(
    "env_vars,expected",
    [
        ({}, False),
        ({"CI": "true"}, True),
        ({"CI": "1"}, True),
        ({"REQUIRE_POSTGRES": "true"}, True),
        ({"REQUIRE_POSTGRES": "1"}, True),
        ({"APP_ENV": "production"}, True),
        ({"APP_ENV": "prod"}, True),
        ({"APP_ENV": "staging"}, True),
        ({"APP_ENV": "development"}, False),
    ],
)
def test_is_live_or_ci_environment(env_vars, expected):
    """Verify live/CI environment detection strictly identifies mandatory environments."""
    with patch.dict(os.environ, env_vars, clear=True):
        assert smoke_test.is_live_or_ci_environment() is expected


MOCK_VALID_TOKEN = "mock-valid-bearer-token"
MOCK_EXPIRED_TOKEN = "mock-expired-bearer-token"
MOCK_PRIMARY_TENANT_ID = "biz_mock_primary"
MOCK_OTHER_TENANT_ID = "biz_mock_other_tenant"


def _build_mock_client(
    health_status: str,
    db_status: str,
    include_auth: bool = True,
    valid_token: str = MOCK_VALID_TOKEN,
    expired_token: str = MOCK_EXPIRED_TOKEN,
    primary_tenant_id: str = MOCK_PRIMARY_TENANT_ID,
    other_tenant_id: str = MOCK_OTHER_TENANT_ID,
):
    """Construct mock client responding to smoke test endpoints with realistic auth simulation."""
    mock_client = MagicMock()

    if include_auth:
        mock_client.auth_token = valid_token
        mock_client.auth_headers = {
            "Authorization": f"Bearer {valid_token}",
            "X-Business-ID": primary_tenant_id,
        }
        mock_client.expired_token_headers = {
            "Authorization": f"Bearer {expired_token}",
            "X-Business-ID": primary_tenant_id,
        }
        mock_client.unauthorized_tenant_headers = {
            "Authorization": f"Bearer {valid_token}",
            "X-Business-ID": other_tenant_id,
        }
    else:
        mock_client.auth_token = None
        mock_client.auth_headers = None
        mock_client.expired_token_headers = None
        mock_client.unauthorized_tenant_headers = None

    def _authenticate_request(kwargs):
        """Simulate auth dependency for protected endpoints (forecast, investigation)."""
        headers = kwargs.get("headers") or {}
        auth_header = headers.get("Authorization", "")
        if not auth_header or not auth_header.startswith("Bearer "):
            return 401, {"detail": "Missing or invalid authorization header"}

        token = auth_header[7:].strip()
        if not token or "invalid" in token.lower() or "forged" in token.lower():
            return 401, {"detail": "Invalid or forged token"}
        if token == expired_token or "expired" in token.lower():
            return 401, {"detail": "Token has expired"}
        if token != valid_token:
            return 401, {"detail": "Could not validate credentials"}

        biz_id = headers.get("X-Business-ID")
        if biz_id and biz_id == other_tenant_id:
            return 403, {"detail": "Access to requested business workspace is forbidden"}

        return 200, None

    def _get(url, **kwargs):
        resp = MagicMock()
        if url == "/":
            resp.status_code = 200
            resp.json.return_value = {
                "name": "NEXUS",
                "title": "NEXUS - Agentic Business Intelligence Platform",
                "health": "/api/v1/health",
                "readiness": "/api/v1/health/ready",
            }
        elif url == "/api/v1/health/live":
            resp.status_code = 200
            resp.json.return_value = {"status": "alive"}
            resp.headers = {"X-Request-ID": kwargs.get("headers", {}).get("X-Request-ID", "req-1"), "X-Process-Time-Ms": "1.2"}
        elif url == "/api/v1/health":
            resp.status_code = 200
            resp.json.return_value = {
                "status": health_status,
                "database": {"status": db_status},
            }
        elif url == "/api/v1/data/health":
            resp.status_code = 200
            resp.json.return_value = {"layer": "data_layer", "registered_models": 6}
        elif url == "/api/v1/analytics/summary":
            resp.status_code = 200
            resp.json.return_value = {
                "success": True,
                "data": {"net_sales": 100.0, "orders": 5, "average_order_value": 20.0, "gross_profit": 50.0},
                "evidence": {"source": "db"},
            }
        else:
            resp.status_code = 404
        return resp

    def _post(url, **kwargs):
        resp = MagicMock()
        if url == "/api/v1/semantic/resolve":
            query = kwargs.get("json", {}).get("query", "")
            resp.status_code = 200
            if "turnover" in query:
                resp.json.return_value = {"canonical_name": "net_revenue", "is_ambiguous": True}
            else:
                resp.json.return_value = {"canonical_name": "net_revenue", "is_ambiguous": False}
        elif url == "/api/v1/knowledge/search":
            resp.status_code = 200
            resp.json.return_value = {"chunks": [{"text": "policy"}]}
        elif url == "/api/v1/forecast/analyze":
            status_code, error_body = _authenticate_request(kwargs)
            if status_code != 200:
                resp.status_code = status_code
                resp.json.return_value = error_body
                return resp

            query = kwargs.get("json", {}).get("query", "")
            if "48 months" in query:
                resp.status_code = 422
                resp.json.return_value = {"detail": "Forecast horizon exceeds maximum allowed limit"}
            else:
                resp.status_code = 200
                resp.json.return_value = {"target_metric": "revenue", "predictions": [1, 2, 3]}
        elif url == "/api/v1/investigation/analyze":
            status_code, error_body = _authenticate_request(kwargs)
            if status_code != 200:
                resp.status_code = status_code
                resp.json.return_value = error_body
                return resp

            resp.status_code = 200
            resp.json.return_value = {"summary": "declined", "hypotheses": ["h1"], "status": "completed"}
        elif url == "/api/v1/agent/analyze":
            resp.status_code = 200
            resp.json.return_value = {"status": "completed", "evidence": {}}
        elif url == "/api/v1/data/ingest/csv":
            resp.status_code = 400
        else:
            resp.status_code = 404
        return resp

    mock_client.get = _get
    mock_client.post = _post
    return mock_client


def test_smoke_test_fails_on_degraded_in_ci():
    """Verify smoke test fails with AssertionError when health is degraded in CI mode."""
    mock_client = _build_mock_client(health_status="degraded", db_status="disconnected")
    with patch.dict(os.environ, {"CI": "true"}, clear=True):
        with pytest.raises(AssertionError, match="Release gate status must be 'healthy' in CI/production"):
            smoke_test.run_smoke_test(lambda: mock_client)


def test_smoke_test_fails_on_degraded_when_require_healthy_flag():
    """Verify smoke test fails with AssertionError when require_healthy is explicitly passed."""
    mock_client = _build_mock_client(health_status="degraded", db_status="disconnected")
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(AssertionError, match="Release gate status must be 'healthy' in CI/production"):
            smoke_test.run_smoke_test(lambda: mock_client, require_healthy=True)


def test_smoke_test_allows_degraded_in_development_fallback():
    """Verify smoke test allows degraded status when running in local development mode without CI flags."""
    mock_client = _build_mock_client(health_status="degraded", db_status="disconnected")
    with patch.dict(os.environ, {}, clear=True):
        # Should not raise
        smoke_test.run_smoke_test(lambda: mock_client, require_healthy=False)


def test_smoke_test_passes_when_healthy_in_ci():
    """Verify smoke test completes all steps when healthy under strict CI mode."""
    mock_client = _build_mock_client(health_status="healthy", db_status="connected")
    with patch.dict(os.environ, {"CI": "true", "REQUIRE_POSTGRES": "true"}, clear=True):
        smoke_test.run_smoke_test(lambda: mock_client, require_healthy=True)


def test_mock_client_forecast_security_rejections():
    """Verify mock client accurately simulates security gates on forecast endpoint."""
    mock_client = _build_mock_client(health_status="healthy", db_status="connected")

    # 1. Unauthenticated -> 401
    resp_unauth = mock_client.post("/api/v1/forecast/analyze", json={"query": "Forecast revenue"})
    assert resp_unauth.status_code == 401

    # 2. Invalid token -> 401
    resp_inv = mock_client.post(
        "/api/v1/forecast/analyze",
        json={"query": "Forecast revenue"},
        headers={"Authorization": "Bearer invalid.forged.jwt.token"},
    )
    assert resp_inv.status_code == 401

    # 3. Expired token -> 401
    resp_exp = mock_client.post(
        "/api/v1/forecast/analyze",
        json={"query": "Forecast revenue"},
        headers=mock_client.expired_token_headers,
    )
    assert resp_exp.status_code == 401

    # 4. Cross-tenant access -> 403
    resp_idor = mock_client.post(
        "/api/v1/forecast/analyze",
        json={"query": "Forecast revenue"},
        headers=mock_client.unauthorized_tenant_headers,
    )
    assert resp_idor.status_code == 403

    # 5. Authenticated valid request -> 200
    resp_valid = mock_client.post(
        "/api/v1/forecast/analyze",
        json={"query": "Forecast revenue for next 3 months"},
        headers=mock_client.auth_headers,
    )
    assert resp_valid.status_code == 200
    assert resp_valid.json()["target_metric"] == "revenue"
    assert len(resp_valid.json()["predictions"]) == 3

    # 6. Out-of-bounds horizon -> 422
    resp_horizon = mock_client.post(
        "/api/v1/forecast/analyze",
        json={"query": "Forecast revenue for next 48 months"},
        headers=mock_client.auth_headers,
    )
    assert resp_horizon.status_code == 422


def test_mock_client_investigation_security_rejections():
    """Verify mock client accurately simulates security gates on investigation endpoint."""
    mock_client = _build_mock_client(health_status="healthy", db_status="connected")

    # 1. Unauthenticated -> 401
    resp_unauth = mock_client.post("/api/v1/investigation/analyze", json={"query": "Why revenue declined"})
    assert resp_unauth.status_code == 401

    # 2. Invalid token -> 401
    resp_inv = mock_client.post(
        "/api/v1/investigation/analyze",
        json={"query": "Why revenue declined"},
        headers={"Authorization": "Bearer invalid.forged.jwt.token"},
    )
    assert resp_inv.status_code == 401

    # 3. Expired token -> 401
    resp_exp = mock_client.post(
        "/api/v1/investigation/analyze",
        json={"query": "Why revenue declined"},
        headers=mock_client.expired_token_headers,
    )
    assert resp_exp.status_code == 401

    # 4. Cross-tenant access -> 403
    resp_idor = mock_client.post(
        "/api/v1/investigation/analyze",
        json={"query": "Why revenue declined"},
        headers=mock_client.unauthorized_tenant_headers,
    )
    assert resp_idor.status_code == 403

    # 5. Authenticated valid request -> 200
    resp_valid = mock_client.post(
        "/api/v1/investigation/analyze",
        json={"query": "Why did revenue decline?"},
        headers=mock_client.auth_headers,
    )
    assert resp_valid.status_code == 200
    assert resp_valid.json()["status"] == "completed"
    assert "hypotheses" in resp_valid.json()


def test_smoke_test_fails_without_auth_headers():
    """Verify smoke test raises AssertionError if client supplies no authentication headers."""
    mock_client = _build_mock_client(health_status="healthy", db_status="connected", include_auth=False)
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(AssertionError, match="Smoke test requires authentication credentials"):
            smoke_test.run_smoke_test(lambda: mock_client)
