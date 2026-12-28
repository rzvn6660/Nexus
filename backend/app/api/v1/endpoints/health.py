"""Health, liveness, and system readiness endpoints for NEXUS."""

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_current_settings
from app.core.auth import get_current_user
from app.core.cache import check_redis_health
from app.core.config import Settings
from app.core.database import check_database_connection, get_db_session
from app.models.tenant import OrganizationMembership, UserIdentity
from app.schemas.health import (
    DatabaseHealth,
    HealthResponse,
    LivenessResponse,
    ReadinessResponse,
    RedisHealth,
)

router = APIRouter()


@router.get(
    "",
    response_model=HealthResponse,
    summary="Service Health Check",
    description="Comprehensive health status evaluating API process, database connectivity, and Redis shared state.",
)
def get_health(
    settings: Settings = Depends(get_current_settings),
) -> HealthResponse:
    """
    Perform a complete system health check.

    Verifies that the API service is responsive and probes database connectivity and shared cache.
    Returns service metadata, runtime environment, and dependency connectivity status.
    """
    db_report = check_database_connection()
    is_db_connected = db_report.get("status") == "connected"

    db_health = DatabaseHealth(
        status=db_report.get("status", "unknown"),
        latency_ms=db_report.get("latency_ms"),
        error=db_report.get("error"),
    )

    redis_data = check_redis_health()
    redis_health = RedisHealth(**redis_data)

    # Determine overall status:
    # If DB is down -> degraded
    # If Redis is required and unavailable/reconnecting -> degraded
    # If Redis was configured with a URL but is failing -> degraded
    # If Redis is optional (dev) or connected -> optimal
    redis_healthy = True
    if redis_health.required:
        redis_healthy = redis_health.shared_state_available
    elif redis_health.status in ("reconnecting", "unavailable"):
        redis_healthy = False

    is_optimal = is_db_connected and redis_healthy

    return HealthResponse(
        status="healthy" if is_optimal else "degraded",
        service="nexus",
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        timestamp=datetime.now(UTC),
        dependency_status="optimal" if is_optimal else "degraded",
        database=db_health,
        redis=redis_health,
    )


@router.get(
    "/live",
    response_model=LivenessResponse,
    summary="Process Liveness Probe",
    description="Lightweight probe verifying that the ASGI process is running and accepting requests.",
)
def get_liveness() -> LivenessResponse:
    """Lightweight liveness probe for container orchestrators.

    CRITICAL: Strictly independent of Redis or database outages to prevent restart loops.
    """
    return LivenessResponse(
        status="alive",
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Service Readiness Probe",
    description="Readiness probe verifying backend dependencies (PostgreSQL, Redis shared state).",
)
def get_readiness() -> Response:
    """
    Readiness probe verifying database connectivity and Redis shared state.

    In production (or when Redis is required for shared security state),
    readiness strictly requires shared Redis state to be available.
    In development with optional Redis, readiness gates only on database connectivity.
    Returns HTTP 200 when ready, HTTP 503 when dependencies are unreachable.
    """
    db_report = check_database_connection()
    is_db_connected = db_report.get("status") == "connected"

    db_health = DatabaseHealth(
        status=db_report.get("status", "unknown"),
        latency_ms=db_report.get("latency_ms"),
        error=db_report.get("error"),
    )

    redis_data = check_redis_health()
    redis_health = RedisHealth(**redis_data)

    redis_ready = True
    if redis_health.required:
        redis_ready = redis_health.shared_state_available

    is_ready = is_db_connected and redis_ready

    resp_data = ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        service="nexus",
        timestamp=datetime.now(UTC),
        database=db_health,
        redis=redis_health,
    )

    if not is_ready:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=resp_data.model_dump(mode="json"),
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=resp_data.model_dump(mode="json"),
    )


@router.get(
    "/operations",
    summary="Truthful Operational Health & Security Configuration Status (Owner/Admin)",
)
def get_operational_health(
    current_user: UserIdentity = Depends(get_current_user),
    settings: Settings = Depends(get_current_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return honest subsystem states — never claims healthy merely because a container runs."""
    is_mgr = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.role.in_(("owner", "admin")),
        )
        .first()
        is not None
    )
    if not is_mgr:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner or admin role required for operational health diagnostics.",
        )

    db_report = check_database_connection()
    db_ok = db_report.get("status") == "connected"
    migration_rev: str | None = None
    migration_state = "NOT_VERIFIED"
    if db_ok:
        try:
            row = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one_or_none()
            migration_rev = str(row) if row else None
            migration_state = "HEALTHY" if migration_rev else "NOT_CONFIGURED"
        except Exception:  # noqa: BLE001
            migration_state = "NOT_VERIFIED"

    data_dir = Path(getattr(settings, "DATA_DIR", "data"))
    storage_state = "HEALTHY" if data_dir.exists() and os.access(data_dir, os.W_OK) else "DEGRADED"
    redis_data = check_redis_health()
    redis_state = (
        "HEALTHY"
        if redis_data.get("shared_state_available")
        else ("UNAVAILABLE" if redis_data.get("required") else "NOT_CONFIGURED")
    )
    sched_enabled = bool(getattr(settings, "CONTINUOUS_SCHEDULER_ENABLED", False))
    from app.core.backup_destination import (
        get_backup_destination_status,
        summarize_local_backup_ops,
    )
    from app.core.field_encryption import get_field_encryption_status
    from app.core.key_provider import serialize_key_provider_status
    from app.core.tenant_rls import ALL_RLS_TENANT_TABLES
    from app.services.notification_service import NotificationService

    notif_status = NotificationService.get_provider_status()
    key_status = serialize_key_provider_status()
    dest_status = get_backup_destination_status()
    local_backup_ops = summarize_local_backup_ops()
    field_enc_status = get_field_encryption_status()
    llm_enabled = bool(os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY"))
    app_role_non_bypass: bool | None = None
    if db_ok and db.get_bind() is not None and db.get_bind().dialect.name == "postgresql":
        try:
            row = db.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            ).one_or_none()
            if row is not None:
                app_role_non_bypass = (not bool(row[0])) and (not bool(row[1]))
        except Exception:
            app_role_non_bypass = None
    effective_hosts = settings.get_effective_allowed_hosts()
    raw_hosts = (
        list(settings.ALLOWED_HOSTS)
        if isinstance(settings.ALLOWED_HOSTS, list)
        else [str(settings.ALLOWED_HOSTS)]
    )
    rls_enforced_runtime = migration_rev == "056_tenant_rls_policies" and app_role_non_bypass is True

    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "environment": settings.APP_ENV,
        "subsystems": {
            "api": {"status": "HEALTHY", "version": settings.APP_VERSION},
            "database": {"status": "HEALTHY" if db_ok else "UNAVAILABLE", "latency_ms": db_report.get("latency_ms")},
            "migration": {"status": migration_state, "revision": migration_rev},
            "storage": {"status": storage_state, "writable": storage_state == "HEALTHY"},
            "redis": {"status": redis_state, "shared_state_available": bool(redis_data.get("shared_state_available"))},
            "scheduler": {"status": "HEALTHY" if sched_enabled else "NOT_CONFIGURED", "enabled": sched_enabled},
            "notifications": {
                "status": "HEALTHY" if notif_status["email"]["configured"] else "NOT_CONFIGURED",
                "mode": notif_status["email"]["status"],
                "in_app_status": notif_status["in_app"]["status"],
                "email_provider": notif_status["email"]["provider_name"],
                "scheduler_enabled": False,
            },
            "backup_encryption": {
                "status": "HEALTHY" if key_status["configured"] else "NOT_CONFIGURED",
                "key_present": key_status["configured"],
                "key_provider": key_status["provider_type"],
                "external_kms_verified": key_status["external_kms_verified"],
                "restore_drill": "NOT_VERIFIED_RUNTIME",
            },
            "backup_destination": {
                "status": dest_status["status"],
                "destination_type": dest_status["destination_type"],
                "offsite_verified": dest_status["offsite_verified"],
                "worm_verified": dest_status["worm_verified"],
                "overwrite_protected": dest_status.get("overwrite_protected", False),
                "public_access_blocked": dest_status.get("public_access_blocked", False),
                "local_status": local_backup_ops["local_status"],
                "backup_count": local_backup_ops["backup_count"],
                "last_backup_id": local_backup_ops["last_backup_id"],
                "last_backup_at": local_backup_ops["last_backup_at"],
                "source_revision": local_backup_ops["source_revision"],
                "retention_locked_count": local_backup_ops["retention_locked_count"],
            },
            "field_encryption": field_enc_status,
            "rls_policy_layer": {
                "status": (
                    "ENABLED_ENFORCED"
                    if rls_enforced_runtime
                    else (
                        "MIGRATION_056_UNENFORCED_ROLE"
                        if migration_rev == "056_tenant_rls_policies"
                        else "CONFIGURED_PENDING_MIGRATION_056"
                    )
                ),
                "table_count": len(ALL_RLS_TENANT_TABLES),
                "app_role_non_bypass": app_role_non_bypass,
                "enforcement_verified_runtime": rls_enforced_runtime,
            },
            "allowed_hosts": {
                "status": "HEALTHY" if ("*" not in raw_hosts and bool(effective_hosts)) else "NOT_CONFIGURED",
                "restricted": "*" not in raw_hosts and bool(effective_hosts),
                "wildcard_present": "*" in raw_hosts,
            },
            "external_llm": {"status": "HEALTHY" if llm_enabled else "NOT_CONFIGURED", "configured": llm_enabled},
            "api_docs": {
                "status": "HEALTHY",
                "exposed": settings.effective_api_docs_enabled(),
                "policy": "DEV_TEST_ONLY_DEFAULT_OFF_STAGING_PROD",
            },
        },
    }
