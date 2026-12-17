"""WP-12B Backend Reliability & Redis Auth Resilience Regression Tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

import pytest
from app.core.auth import verify_user_business_role
from app.core.cache import CacheClient, _RedisCacheBackend
from app.core.config import settings
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _make_shared_cache(*, exists_side_effect) -> CacheClient:
    cache = CacheClient(redis_url=None, min_cooldown=1.0, max_cooldown=10.0)
    mock_redis = MagicMock()
    mock_redis.ping.return_value = True
    mock_redis.exists.side_effect = exists_side_effect
    cache._redis_backend = mock_redis
    cache._failure_count = 0
    return cache


def test_wp12b_01_redis_backend_configures_bounded_retry_and_health_check() -> None:
    """Verify _RedisCacheBackend enables single bounded retry and 30s health checks."""
    backend = _RedisCacheBackend("redis://127.0.0.1:6379/0")
    try:
        kwargs = backend._client.connection_pool.connection_kwargs
        assert kwargs.get("socket_timeout") == 2.0
        assert kwargs.get("socket_connect_timeout") == 2.0
        assert kwargs.get("retry_on_timeout") is True
        assert kwargs.get("health_check_interval") == 30
        retry = kwargs.get("retry")
        assert retry is not None
        assert retry._retries == 1
    finally:
        backend.close()


def test_wp12b_02_valid_and_revoked_tokens_when_redis_healthy() -> None:
    """Verify valid tokens pass and revoked tokens are rejected when Redis is healthy."""
    healthy_cache = _make_shared_cache(exists_side_effect=lambda key: key.endswith("revoked-jti"))
    with (
        patch("app.core.cache.get_cache", return_value=healthy_cache),
        patch.object(settings, "REDIS_FAIL_CLOSED", True),
    ):
        assert AuthService.is_token_revoked("valid-jti") is False
        assert AuthService.is_token_revoked("revoked-jti") is True


def test_wp12b_03_redis_timeout_fails_closed_with_503_and_recovers() -> None:
    """Verify Redis TimeoutError returns HTTP 503 under fail_closed=True and recovers once Redis ping succeeds."""
    failing_cache = _make_shared_cache(exists_side_effect=TimeoutError("simulated socket timeout"))
    with (
        patch("app.core.cache.get_cache", return_value=failing_cache),
        patch.object(settings, "REDIS_FAIL_CLOSED", True),
    ):
        with pytest.raises(HTTPException) as exc_info:
            AuthService.is_token_revoked("some-jti")
        assert exc_info.value.status_code == 503

        # During cooldown, subsequent concurrent requests fail fast without hammering Redis
        calls_before = failing_cache._redis_backend.exists.call_count
        with pytest.raises(HTTPException) as exc_info2:
            AuthService.is_token_revoked("some-jti-2")
        assert exc_info2.value.status_code == 503
        assert failing_cache._redis_backend.exists.call_count == calls_before

        # Simulate cooldown expiry and healthy Redis recovery
        failing_cache._last_probe_time = 0.0
        failing_cache._redis_backend.exists.side_effect = lambda _k: False
        assert failing_cache.is_shared_backend is True
        assert AuthService.is_token_revoked("some-jti-3") is False


def test_wp12b_04_concurrent_auth_requests_safe_and_no_retry_storm() -> None:
    """Verify concurrent auth checks succeed cleanly when healthy and avoid retry storms when degraded."""
    healthy_cache = _make_shared_cache(exists_side_effect=lambda _k: False)
    with (
        patch("app.core.cache.get_cache", return_value=healthy_cache),
        patch.object(settings, "REDIS_FAIL_CLOSED", True),
        ThreadPoolExecutor(max_workers=12) as pool,
    ):
        results = list(pool.map(lambda i: AuthService.is_token_revoked(f"jti-{i}"), range(24)))
    assert results == [False] * 24

    degraded_cache = _make_shared_cache(exists_side_effect=TimeoutError("down"))
    with (
        patch("app.core.cache.get_cache", return_value=degraded_cache),
        patch.object(settings, "REDIS_FAIL_CLOSED", True),
        ThreadPoolExecutor(max_workers=8) as pool,
    ):
        def _probe(i: int) -> int:
            try:
                AuthService.is_token_revoked(f"jti-{i}")
                return 200
            except HTTPException as exc:
                return exc.status_code

        statuses = list(pool.map(_probe, range(16)))
    assert statuses == [503] * 16
    assert degraded_cache._redis_backend.exists.call_count <= 8


def test_wp12b_05_tenant_isolation_preserved() -> None:
    """Verify cross-tenant access remains strictly rejected (403) regardless of worker/cache config."""
    eng = create_engine("sqlite:///:memory:")
    Organization.__table__.create(eng)
    Business.__table__.create(eng)
    UserIdentity.__table__.create(eng)
    OrganizationMembership.__table__.create(eng)
    SessionLocal = sessionmaker(bind=eng)

    with SessionLocal() as db:
        db.add_all([
            Organization(id="org_a", name="Org A", slug="org-a", status="active"),
            Organization(id="org_b", name="Org B", slug="org-b", status="active"),
            Business(id="biz_a", organization_id="org_a", name="Biz A", currency="AED", status="active"),
            Business(id="biz_b", organization_id="org_b", name="Biz B", currency="AED", status="active"),
            UserIdentity(id="usr_a", email="a@nexus.test", password_hash="x", full_name="A", is_active=True),
            OrganizationMembership(organization_id="org_a", user_id="usr_a", role="owner"),
        ])
        db.commit()

        user_a = db.get(UserIdentity, "usr_a")
        ctx = verify_user_business_role(
            db=db,
            user=user_a,
            business_id="biz_a",
            allowed_roles={"owner", "admin"},
            action="read",
        )
        assert ctx.business_id == "biz_a"

        with pytest.raises(HTTPException) as exc:
            verify_user_business_role(
                db=db,
                user=user_a,
                business_id="biz_b",
                allowed_roles={"owner", "admin"},
                action="read",
            )
        assert exc.value.status_code == 403
    eng.dispose()
