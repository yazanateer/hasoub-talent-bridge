from fastapi import APIRouter

from app.api import (
    admin_dashboard,
    admin_external_companies,
    admin_external_ingestion,
    admin_external_review,
    admin_jobs,
    admin_referrer_threads,
    candidate_jobs,
    health,
    internal_jobs,
    public_jobs,
    referrer_jobs,
    referrer_threads,
)

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(admin_jobs.router, prefix="/admin/jobs", tags=["admin-jobs"])
api_router.include_router(referrer_jobs.router, prefix="/referrer/jobs", tags=["referrer-jobs"])
api_router.include_router(candidate_jobs.router, prefix="/candidate/jobs", tags=["candidate-jobs"])
# public-job-board: Open_Jobs for Visitors, no session.
api_router.include_router(public_jobs.router, prefix="/public/jobs", tags=["public-jobs"])
# Job_Read_Contract v1: service-to-service only; never routed publicly.
api_router.include_router(internal_jobs.router, prefix="/internal/v1/jobs", tags=["internal"])
# threads: Referrer and HL_Admin Referrer_Threads.
api_router.include_router(referrer_threads.router, prefix="/referrer", tags=["referrer-threads"])
api_router.include_router(admin_referrer_threads.router, prefix="/admin", tags=["admin-threads"])
# admin-dashboard-and-analytics: the job parts of the Admin_Workspace.
api_router.include_router(
    admin_dashboard.router, prefix="/admin/dashboard", tags=["admin-dashboard"]
)
# external-job-feed: HL_Admin feed configuration (companies, Sources, approval).
api_router.include_router(
    admin_external_companies.router,
    prefix="/admin/external-jobs/companies",
    tags=["admin-external-jobs"],
)
api_router.include_router(
    admin_external_review.router,
    prefix="/admin/external-jobs/review-queue",
    tags=["admin-external-jobs"],
)
api_router.include_router(
    admin_external_ingestion.router,
    prefix="/admin/external-jobs/ingestion-runs",
    tags=["admin-external-jobs"],
)
