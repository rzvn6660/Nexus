"""NEXUS FastAPI Application Entrypoint.

Starts backend API server with structured logging, CORS handling,
request correlation tracking, production error shielding, and versioned routing.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import root_api_router
from app.core.config import settings
from app.core.database import check_database_connection, engine
from app.core.logging import get_logger, setup_logging
from app.core.middleware import (
    PrometheusMetricsMiddleware,
    RequestCorrelationMiddleware,
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
)
from starlette.middleware.trustedhost import TrustedHostMiddleware
from app.core.sentry import init_sentry

# Initialize structured logging
setup_logging()
logger = get_logger("nexus.main")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Lifespan context manager handling application startup and shutdown tasks."""
    logger.info(
        f"Starting {settings.APP_NAME} v{settings.APP_VERSION} "
        f"[env={settings.APP_ENV}, debug={settings.DEBUG}]"
    )

    # Initialize optional error tracking (safe when SENTRY_DSN unset)
    init_sentry(process_name="api")

    # Validate database connectivity on startup
    db_status = check_database_connection()
    if db_status.get("status") == "connected":
        logger.info(
            f"Database connectivity established successfully (latency: {db_status.get('latency_ms')}ms)"
        )
    else:
        logger.warning(
            f"Database not reachable at startup ({db_status.get('error', 'unknown')}). "
            "Ensure PostgreSQL is running via Docker or local service."
        )

    # Phase 29 & 31: Continuous Intelligence Background Scheduler
    from app.analytics.continuous.scheduler import continuous_scheduler

    if settings.CONTINUOUS_SCHEDULER_ENABLED and settings.CONTINUOUS_SCHEDULER_AUTOSTART:
        continuous_scheduler.start()
        logger.info("Continuous intelligence scheduler started in web application lifespan.")
    elif settings.CONTINUOUS_SCHEDULER_ENABLED:
        logger.info(
            "Continuous intelligence scheduler web autostart disabled (CONTINUOUS_SCHEDULER_AUTOSTART=False). "
            "Dedicated background worker process must be provisioned."
        )

    # Phase 23.6 & 31B: Initialize and observe shared cache status (safe, no secrets logged)
    from app.core.cache import close_cache, get_cache

    cache_status = get_cache().get_status()
    logger.info(
        "Shared cache initialized [mode=%s, shared=%s, available=%s]",
        cache_status["backend_mode"],
        cache_status["is_shared_backend"],
        cache_status["is_available"],
    )

    # Phase 1K.1: Enforce fail-closed startup when Redis shared state is mandatory
    is_redis_mandatory = bool(
        getattr(settings, "REDIS_REQUIRED", False)
        or (settings.is_production and getattr(settings, "REDIS_FAIL_CLOSED", False))
    )
    if is_redis_mandatory and not cache_status["is_shared_backend"]:
        raise RuntimeError(
            "Application startup aborted: Shared Redis backend is mandatory for security state "
            "(REDIS_REQUIRED=True or production REDIS_FAIL_CLOSED=True), but Redis is unreachable."
        )

    yield

    logger.info(f"Shutting down {settings.APP_NAME}...")
    if continuous_scheduler.is_running:
        await continuous_scheduler.stop(timeout_seconds=5.0)

    # Clean cache client connection pool disposal
    close_cache()
    logger.info("Shared cache connection pools disposed cleanly.")

    engine.dispose()
    logger.info("Database engine connections disposed cleanly.")


def create_application() -> FastAPI:
    """Application factory for NEXUS FastAPI server."""
    expose_docs = settings.effective_api_docs_enabled()
    app = FastAPI(
        title=settings.APP_TITLE,
        version=settings.APP_VERSION,
        description=(
            "NEXUS is an Agentic Business Intelligence Platform designed to augment "
            "professional data analysts and empower business decision-makers. "
            "Where Business Data Becomes Intelligence."
        ),
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
        lifespan=lifespan,
    )

    # Request correlation, metrics, size limit, and security headers middleware
    app.add_middleware(PrometheusMetricsMiddleware)
    app.add_middleware(RequestCorrelationMiddleware)
    app.add_middleware(RequestSizeLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    # TrustedHostMiddleware: fail closed in production if ALLOWED_HOSTS is missing or wildcarded.
    allowed_hosts = settings.get_effective_allowed_hosts()
    if settings.is_production and not allowed_hosts:
        raise RuntimeError(
            "Production startup failed: ALLOWED_HOSTS must list explicit non-wildcard hostnames when APP_ENV=production."
        )
    if allowed_hosts and allowed_hosts != ["*"]:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)

    # Cross-Origin Resource Sharing (strictly sanitized for production)
    allowed_origins = settings.get_sanitized_cors_origins()
    if allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "Accept",
                "Origin",
                "X-API-Key",
                "X-Business-ID",
                "X-Request-ID",
                "X-Correlation-ID",
                "Idempotency-Key",
            ],
        )

    # Global unhandled exception handler: shields internal tracebacks in production
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        correlation_id = getattr(request.state, "correlation_id", "-")
        logger.error(
            f"Unhandled server exception on {request.method} {request.url.path}: {exc}",
            exc_info=exc,
            extra={"correlation_id": correlation_id},
        )
        if settings.DEBUG:
            detail_msg = f"Internal server error: {exc!s}"
        else:
            detail_msg = (
                f"An internal error occurred. Please contact system support "
                f"referencing correlation ID: {correlation_id}"
            )
        return JSONResponse(
            status_code=500,
            content={"detail": detail_msg, "correlation_id": correlation_id},
        )

    # API Routing
    app.include_router(root_api_router, prefix="/api")

    # Root-level health aliases for standard container/CLI probes
    from app.api.v1.endpoints.health import get_health, get_liveness, get_readiness
    app.add_api_route("/health", get_health, methods=["GET"], include_in_schema=False)
    app.add_api_route("/health/ready", get_readiness, methods=["GET"], include_in_schema=False)
    app.add_api_route("/health/live", get_liveness, methods=["GET"], include_in_schema=False)

    @app.get("/", summary="Root Index", tags=["system"])
    def root_index() -> dict[str, str | None]:
        """Root landing endpoint providing system identification and navigation."""
        return {
            "name": settings.APP_NAME,
            "title": settings.APP_TITLE,
            "version": settings.APP_VERSION,
            "tagline": "Where Business Data Becomes Intelligence.",
            "docs": "/docs" if expose_docs else None,
            "health": "/api/health",
            "liveness": "/api/health/live",
            "readiness": "/api/health/ready",
        }

    return app


app = create_application()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.BACKEND_HOST,
        port=settings.BACKEND_PORT,
        reload=settings.DEBUG,
    )
