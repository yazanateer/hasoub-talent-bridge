from fastapi import APIRouter

from app.api import admin_review, candidates, health

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(candidates.router, prefix="/candidates", tags=["candidates"])
api_router.include_router(admin_review.router, prefix="/admin", tags=["admin-review"])
