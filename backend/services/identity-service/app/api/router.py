from fastapi import APIRouter

from app.api import accounts, auth, health, internal_accounts

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(accounts.router, prefix="/accounts", tags=["accounts"])
# Service-to-service only; production ingress must not route `/internal` publicly.
api_router.include_router(internal_accounts.router, prefix="/internal", tags=["internal"])
