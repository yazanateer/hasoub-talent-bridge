from fastapi import APIRouter

from app.api import (
    admin_matching,
    assistant,
    erasure,
    guidance,
    health,
    insights,
    internal_events,
    matches,
    parse,
)

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(parse.router, tags=["parse"])
api_router.include_router(erasure.router, tags=["erasure"])
api_router.include_router(matches.router)
api_router.include_router(guidance.router)
api_router.include_router(admin_matching.router)
api_router.include_router(internal_events.router)
api_router.include_router(assistant.router)
api_router.include_router(insights.router)
