from fastapi import APIRouter

from app.api import (
    admin_applications,
    admin_dashboard,
    candidate_applications,
    health,
    internal_applied_jobs,
    internal_dashboard,
    internal_referral_counts,
)

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(
    candidate_applications.router,
    prefix="/candidate/applications",
    tags=["candidate-applications"],
)
api_router.include_router(
    admin_applications.router, prefix="/admin/applications", tags=["admin-applications"]
)
api_router.include_router(
    admin_dashboard.router, prefix="/admin/dashboard", tags=["admin-dashboard"]
)
# Referral_Count_Contract v1: service-to-service only; never routed publicly.
api_router.include_router(
    internal_referral_counts.router, prefix="/internal/v1/referral-counts", tags=["internal"]
)
# Applied_Jobs_Contract v1 (job-alerts): service-to-service only; never routed publicly.
api_router.include_router(
    internal_applied_jobs.router, prefix="/internal/v1/applied-jobs", tags=["internal"]
)
# admin-dashboard-and-analytics: Job_Application_Count and Candidate_Activity contracts v1.
api_router.include_router(
    internal_dashboard.job_counts_router,
    prefix="/internal/v1/job-application-counts",
    tags=["internal"],
)
api_router.include_router(
    internal_dashboard.candidate_activity_router,
    prefix="/internal/v1/candidate-activity",
    tags=["internal"],
)
