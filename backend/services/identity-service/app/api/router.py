from fastapi import APIRouter

from app.api import (
    accounts,
    admin_referrers,
    auth,
    google_auth,
    health,
    internal_accounts,
    internal_hl_recipients,
    internal_referrers,
    referrers,
)

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
# Sign in with Google (google-sign-in): /auth/options and /auth/google/*.
api_router.include_router(google_auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(accounts.router, prefix="/accounts", tags=["accounts"])
# Service-to-service only; production ingress must not route `/internal` publicly.
api_router.include_router(internal_accounts.router, prefix="/internal", tags=["internal"])
api_router.include_router(referrers.router, prefix="/referrers", tags=["referrers"])
api_router.include_router(
    admin_referrers.router, prefix="/admin/referrers", tags=["admin-referrers"]
)
# Referrer_Standing contract, versioned (referrers-and-jobs D3); never routed publicly.
api_router.include_router(
    internal_referrers.router, prefix="/internal/v1/referrers", tags=["internal"]
)
# HL_Notification_Recipients contract (threads); never routed publicly.
api_router.include_router(internal_hl_recipients.router, prefix="/internal/v1", tags=["internal"])
