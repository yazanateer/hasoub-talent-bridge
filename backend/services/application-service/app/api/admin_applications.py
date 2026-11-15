"""HL_Admin views of every application, and the Override (Requirements 5, 6, 7).

HL_Admin only (router-level); the service re-checks the role (12.1). There is no
route that creates an Application, changes its Candidate or Job, or edits or
deletes a timeline entry (5.9).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_application_service, require_role
from app.models.enums import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ApplicationStatus
from app.schemas.admin import AdminApplicationPage, ApplicationAdminDetail
from app.schemas.candidate import StatusChangeIn
from app.schemas.errors import ErrorResponse
from app.services.applications import AdminFilters, ApplicationService
from app.services.session import Role, Session

_admin = require_role(Role.HL_ADMIN)

router = APIRouter(dependencies=[Depends(_admin)])


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


@router.get(
    "",
    response_model=AdminApplicationPage,
    responses=_errors(401, 403, 422, 503),
    summary="List applications, most recently changed first",
)
async def list_applications(
    status_: ApplicationStatus | None = Query(default=None, alias="status"),  # noqa: B008
    job_id: uuid.UUID | None = None,
    candidate_account_id: uuid.UUID | None = None,
    needs_attention: bool | None = None,
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    session: Session = Depends(_admin),  # noqa: B008
    applications: ApplicationService = Depends(get_application_service),  # noqa: B008
) -> AdminApplicationPage:
    filters = AdminFilters(
        status=status_,
        job_id=job_id,
        candidate_account_id=candidate_account_id,
        needs_attention=needs_attention,
    )
    return await applications.list_admin(session, filters, cursor, limit)


@router.get(
    "/{application_id}",
    response_model=ApplicationAdminDetail,
    responses=_errors(401, 403, 404, 422, 503),
    summary="Read one application with its timeline",
)
async def get_application(
    application_id: uuid.UUID,
    session: Session = Depends(_admin),  # noqa: B008
    applications: ApplicationService = Depends(get_application_service),  # noqa: B008
) -> ApplicationAdminDetail:
    return await applications.get_admin(session, application_id)


@router.post(
    "/{application_id}/override",
    response_model=ApplicationAdminDetail,
    responses=_errors(401, 403, 404, 422, 503),
    summary="Override an application's status",
)
async def override(
    application_id: uuid.UUID,
    body: StatusChangeIn,
    session: Session = Depends(_admin),  # noqa: B008
    applications: ApplicationService = Depends(get_application_service),  # noqa: B008
) -> ApplicationAdminDetail:
    return await applications.override(session, application_id, body.status)
