"""The Candidate's own applications (applications-external-flow Requirements 1-4, 6, 7).

Candidate only (router-level), and every service method filters by the session's
account id, so no parameter can reach another Candidate's row (12.5). The caller,
the role and the lifecycle state never come from the request body (12.10).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_application_service, get_bearer_token, require_role
from app.models.enums import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.schemas.candidate import (
    ApplicationCandidateRead,
    ApplyIn,
    ApplyResult,
    StatusChangeIn,
    TimelineCandidateRead,
)
from app.schemas.common import Page
from app.schemas.errors import ErrorResponse
from app.services.applications import ApplicationService
from app.services.session import Role, Session

_candidate = require_role(Role.CANDIDATE)

router = APIRouter(dependencies=[Depends(_candidate)])


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


@router.post(
    "",
    response_model=ApplyResult,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": ApplyResult}, **_errors(401, 403, 404, 409, 422, 503)},
    summary="Apply: record Interested and return the job's external link",
)
async def apply(
    body: ApplyIn,
    response: Response,
    session: Session = Depends(_candidate),  # noqa: B008
    token: str = Depends(get_bearer_token),
    applications: ApplicationService = Depends(get_application_service),  # noqa: B008
) -> ApplyResult:
    result = await applications.apply(session, token, body.job_id)
    if not result.created:
        # The Candidate's existing application for this job (1.4).
        response.status_code = status.HTTP_200_OK
    return result


@router.get(
    "",
    response_model=Page[ApplicationCandidateRead],
    responses=_errors(401, 403, 422, 503),
    summary="List my applications, most recently changed first",
)
async def list_own(
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    session: Session = Depends(_candidate),  # noqa: B008
    applications: ApplicationService = Depends(get_application_service),  # noqa: B008
) -> Page[ApplicationCandidateRead]:
    return await applications.list_own(session, cursor, limit)


# Registered before /{application_id} so the path matches.
@router.get(
    "/by-job/{job_id}",
    response_model=ApplicationCandidateRead,
    responses=_errors(401, 403, 404, 422, 503),
    summary="My application for a job; 404 when I have none",
)
async def get_own_for_job(
    job_id: uuid.UUID,
    session: Session = Depends(_candidate),  # noqa: B008
    applications: ApplicationService = Depends(get_application_service),  # noqa: B008
) -> ApplicationCandidateRead:
    return await applications.get_own_for_job(session, job_id)


@router.get(
    "/{application_id}",
    response_model=ApplicationCandidateRead,
    responses=_errors(401, 403, 404, 422, 503),
    summary="Read one of my applications",
)
async def get_own(
    application_id: uuid.UUID,
    session: Session = Depends(_candidate),  # noqa: B008
    applications: ApplicationService = Depends(get_application_service),  # noqa: B008
) -> ApplicationCandidateRead:
    return await applications.get_own(session, application_id)


@router.post(
    "/{application_id}/status",
    response_model=ApplicationCandidateRead,
    responses=_errors(401, 403, 404, 409, 422, 503),
    summary="Self-report a status: I submitted, a later stage, withdrawal or reactivation",
)
async def self_report(
    application_id: uuid.UUID,
    body: StatusChangeIn,
    session: Session = Depends(_candidate),  # noqa: B008
    applications: ApplicationService = Depends(get_application_service),  # noqa: B008
) -> ApplicationCandidateRead:
    return await applications.self_report(session, application_id, body.status)


@router.get(
    "/{application_id}/history",
    response_model=list[TimelineCandidateRead],
    responses=_errors(401, 403, 404, 422, 503),
    summary="The status history of one of my applications",
)
async def own_history(
    application_id: uuid.UUID,
    session: Session = Depends(_candidate),  # noqa: B008
    applications: ApplicationService = Depends(get_application_service),  # noqa: B008
) -> list[TimelineCandidateRead]:
    return await applications.own_history(session, application_id)
