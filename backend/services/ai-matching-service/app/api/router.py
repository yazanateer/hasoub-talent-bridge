from fastapi import APIRouter

from app.api import (
    admin_job_alerts,
    admin_matching,
    assistant,
    candidate_job_alerts,
    erasure,
    guidance,
    health,
    insights,
    internal_events,
    internal_job_normalization,
    job_alert_stop,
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
api_router.include_router(internal_job_normalization.router)
api_router.include_router(assistant.router)
api_router.include_router(insights.router)
api_router.include_router(candidate_job_alerts.router)
api_router.include_router(job_alert_stop.router)
api_router.include_router(admin_job_alerts.router)
