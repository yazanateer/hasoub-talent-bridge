"""Events from the services that own the inputs (matching-and-scoring C3 and C5).

Service-to-service only: ``X-Internal-Key`` is required, and production ingress
must not route ``/internal/*`` publicly. An event only schedules a task; the
worker refreshes the snapshot and computes, so the caller is answered at once.
A lost event costs nothing but time: the reconciler finds the change (7.1, 7.2).
"""

from fastapi import APIRouter, Depends, status

from app.api.deps import get_task_service, require_internal_key
from app.models.matching_enums import MatchTaskKind
from app.schemas.matching import EventAcceptedOut, JobEventIn, ProfileEventIn
from app.services.tasks import MatchTaskService

router = APIRouter(
    prefix="/internal", tags=["matching"], dependencies=[Depends(require_internal_key)]
)


@router.post(
    "/profile-events", status_code=status.HTTP_202_ACCEPTED, response_model=EventAcceptedOut
)
async def profile_event(
    event: ProfileEventIn,
    tasks: MatchTaskService = Depends(get_task_service),  # noqa: B008
) -> EventAcceptedOut:
    """C3: a Candidate confirmed a CV version. Idempotent: a pending task is reused."""
    await tasks.schedule(kind=MatchTaskKind.CANDIDATE_CHANGED, record_id=event.record_id)
    return EventAcceptedOut()


@router.post("/job-events", status_code=status.HTTP_202_ACCEPTED, response_model=EventAcceptedOut)
async def job_event(
    event: JobEventIn,
    tasks: MatchTaskService = Depends(get_task_service),  # noqa: B008
) -> EventAcceptedOut:
    """C5: a Job was created, edited or closed. Idempotent: a pending task is reused."""
    await tasks.schedule(kind=MatchTaskKind.JOB_CHANGED, job_id=event.job_id)
    return EventAcceptedOut()
