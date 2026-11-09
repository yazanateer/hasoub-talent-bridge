from fastapi import APIRouter

from app.api import (
    admin_cv,
    admin_review,
    candidates,
    cv,
    cv_files,
    health,
    internal_matching,
    internal_parse,
)

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(candidates.router, prefix="/candidates", tags=["candidates"])
api_router.include_router(cv.router, prefix="/candidates", tags=["cv"])
api_router.include_router(admin_review.router, prefix="/admin", tags=["admin-review"])
api_router.include_router(admin_cv.router, prefix="/admin", tags=["admin-cv"])
api_router.include_router(internal_parse.router, prefix="/internal", tags=["internal"])
api_router.include_router(internal_matching.router, prefix="/internal", tags=["internal"])
api_router.include_router(cv_files.router, prefix="/cv-files", tags=["cv-files"])
