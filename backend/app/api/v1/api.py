"""API v1 Router aggregation with security boundary."""

from fastapi import APIRouter, Depends

from app.api.v1.endpoints import (
    agent,
    analyst,
    analytics,
    auth,
    bi,
    businesses,
    commercial,
    connectors,
    continuous,
    data,
    finance,
    finance_intelligence,
    forecast,
    gateway,
    health,
    history,
    investigation,
    knowledge,
    merchant_onboarding,
    onboarding,
    organizations,
    pulse,
    semantic,
)
from app.core.security import verify_api_key

# Enforce API Key / Bearer Token authentication on all v1 endpoints when enabled
api_v1_router = APIRouter(dependencies=[Depends(verify_api_key)])

api_v1_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_v1_router.include_router(onboarding.router, prefix="/onboarding", tags=["onboarding"])
api_v1_router.include_router(organizations.router, prefix="/organizations", tags=["organizations"])
api_v1_router.include_router(businesses.router, prefix="/businesses", tags=["businesses"])
api_v1_router.include_router(gateway.router, prefix="/gateway", tags=["gateway"])
api_v1_router.include_router(health.router, prefix="/health", tags=["health"])
api_v1_router.include_router(data.router, prefix="/data", tags=["data"])
api_v1_router.include_router(analytics.router, prefix="/analytics", tags=["analytics"])
api_v1_router.include_router(agent.router, prefix="/agent", tags=["agent"])
api_v1_router.include_router(investigation.router, prefix="/investigation", tags=["investigation"])
api_v1_router.include_router(semantic.router, prefix="/semantic", tags=["semantic"])
api_v1_router.include_router(knowledge.router, prefix="/knowledge", tags=["knowledge"])
api_v1_router.include_router(forecast.router, prefix="/forecast", tags=["forecast"])
api_v1_router.include_router(history.router, prefix="/history", tags=["history", "decisions"])
api_v1_router.include_router(continuous.router, prefix="/continuous", tags=["continuous"])
api_v1_router.include_router(connectors.router, prefix="/connectors", tags=["connectors"])
api_v1_router.include_router(pulse.router, prefix="/pulse", tags=["pulse"])
api_v1_router.include_router(analyst.router, prefix="/analyst", tags=["analyst"])
api_v1_router.include_router(finance.router, prefix="/finance", tags=["finance"])
api_v1_router.include_router(commercial.router, prefix="/commercial", tags=["commercial"])
api_v1_router.include_router(finance_intelligence.router, prefix="/finance/intelligence", tags=["finance-intelligence"])
api_v1_router.include_router(bi.router, prefix="/bi", tags=["bi"])
api_v1_router.include_router(merchant_onboarding.router, prefix="/merchant-onboarding", tags=["merchant-onboarding"])


