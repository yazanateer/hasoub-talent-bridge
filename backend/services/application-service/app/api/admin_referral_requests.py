"""HL_Admin views of every referral request, forward and decline (referral-requests 6, 7).

HL_Admin only (router-level); the service re-checks the role (10.1). There is no
route that creates a request, changes its Candidate, Job or Owning_Referrer, or
edits or deletes a history entry (2.7, 4.2).
"""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, Query

from app.api.deps import get_referral_request_service, require_role
from app.models.enums import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ReferralStatus
from app.schemas.errors import ErrorResponse
from app.schemas.referral_admin import (
    AdminReferralRequestPage,
    ReferralAdminActionIn,
    ReferralRequestAdminDetail,
)
from app.services.referral_requests import ReferralAdminFilters, ReferralRequestService
from app.services.session import Role, Session

_admin = require_role(Role.HL_ADMIN)

router = APIRouter(dependencies=[Depends(_admin)])


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


@router.get(
    "",
    response_model=AdminReferralRequestPage,
    responses=_errors(401, 403, 422, 503),
    summary="List referral requests, most recently changed first",
)
async def list_referral_requests(
    status_: ReferralStatus | None = Query(default=None, alias="status"),  # noqa: B008
    job_id: uuid.UUID | None = None,
    candidate_account_id: uuid.UUID | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    session: Session = Depends(_admin),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> AdminReferralRequestPage:
    filters = ReferralAdminFilters(
        status=status_,
        job_id=job_id,
        candidate_account_id=candidate_account_id,
        created_from=created_from,
        created_to=created_to,
    )
    return await referrals.list_admin(session, filters, cursor, limit)


@router.get(
    "/{request_id}",
    response_model=ReferralRequestAdminDetail,
    responses=_errors(401, 403, 404, 422, 503),
    summary="Read one referral request with its history and context",
)
async def get_referral_request(
    request_id: uuid.UUID,
    session: Session = Depends(_admin),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferralRequestAdminDetail:
    return await referrals.get_admin(session, request_id)


@router.post(
    "/{request_id}/forward",
    response_model=ReferralRequestAdminDetail,
    responses=_errors(401, 403, 404, 409, 422, 503),
    summary="Forward a referral request to the Referrer who owns the job",
)
async def forward(
    request_id: uuid.UUID,
    _body: ReferralAdminActionIn | None = Body(default=None),  # noqa: B008
    session: Session = Depends(_admin),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferralRequestAdminDetail:
    return await referrals.forward_admin(session, request_id)


@router.post(
    "/{request_id}/decline",
    response_model=ReferralRequestAdminDetail,
    responses=_errors(401, 403, 404, 409, 422, 503),
    summary="Decline a referral request on behalf of HL",
)
async def decline(
    request_id: uuid.UUID,
    _body: ReferralAdminActionIn | None = Body(default=None),  # noqa: B008
    session: Session = Depends(_admin),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferralRequestAdminDetail:
    return await referrals.decline_admin_detail(session, request_id)
