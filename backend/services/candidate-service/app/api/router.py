from fastapi import APIRouter

from app.api import (
    admin_cv,
    admin_dashboard,
    admin_review,
    admin_scheduling,
    candidate_file,
    candidate_scheduling,
    candidate_threads,
    candidates,
    cv,
    cv_files,
    deletion,
    health,
    internal_ai_notes,
    internal_applications,
    internal_matching,
    internal_parse,
    meetings,
    my_threads,
)

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(candidates.router, prefix="/candidates", tags=["candidates"])
api_router.include_router(cv.router, prefix="/candidates", tags=["cv"])
api_router.include_router(deletion.router, prefix="/candidates", tags=["deletion"])
api_router.include_router(admin_review.router, prefix="/admin", tags=["admin-review"])
api_router.include_router(admin_cv.router, prefix="/admin", tags=["admin-cv"])
api_router.include_router(candidate_file.router, prefix="/admin", tags=["candidate-file"])
api_router.include_router(deletion.admin_router, prefix="/admin", tags=["admin-deletion"])
api_router.include_router(internal_parse.router, prefix="/internal", tags=["internal"])
api_router.include_router(internal_ai_notes.router, prefix="/internal", tags=["internal"])
api_router.include_router(internal_matching.router, prefix="/internal", tags=["internal"])
# Candidate lookup and placement contracts v1, for application-service.
api_router.include_router(internal_applications.router, prefix="/internal", tags=["internal"])
api_router.include_router(cv_files.router, prefix="/cv-files", tags=["cv-files"])
api_router.include_router(admin_scheduling.router, prefix="/admin", tags=["admin-scheduling"])
api_router.include_router(candidate_scheduling.router, prefix="/candidates/me", tags=["scheduling"])
api_router.include_router(meetings.router, prefix="/meetings", tags=["scheduling"])
# threads: a Candidate's own Candidate_Threads and HL_Admin's by record.
api_router.include_router(my_threads.router, prefix="/candidates/me/threads", tags=["threads"])
api_router.include_router(
    candidate_threads.router,
    prefix="/admin/candidates/{record_id}/threads",
    tags=["admin-threads"],
)
# admin-dashboard-and-analytics: the candidate parts of the Admin_Workspace.
api_router.include_router(
    admin_dashboard.router, prefix="/admin/dashboard", tags=["admin-dashboard"]
)
