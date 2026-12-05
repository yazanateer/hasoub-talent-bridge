"""The Candidate's own referral requests (referral-requests Requirements 1, 4.4, 5).

Candidate only (router-level), and every service method filters by the session's
account id, so no parameter can reach another Candidate's row (10.1, 10.2). The
caller, the Role, the Referrer and the status never come from the request (1.12).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_bearer_token, get_referral_request_service, require_role
from app.models.enums import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.schemas.errors import ErrorResponse
from app.schemas.referral_candidate import (
    ReferralHistoryCandidateRead,
    ReferralRequestCandidatePage,
    ReferralRequestCandidateRead,
    ReferralRequestCreateIn,
)
from app.services.referral_requests import ReferralRequestService
from app.services.session import Role, Session

_candidate = require_role(Role.CANDIDATE)

router = APIRouter(dependencies=[Depends(_candidate)])


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


@router.post(
    "",
    response_model=ReferralRequestCandidateRead,
    status_code=status.HTTP_201_CREATED,
    responses=_errors(401, 403, 404, 409, 422, 503),
    summary="Request a referral on an open Referral_Job",
)
async def create(
    body: ReferralRequestCreateIn,
    session: Session = Depends(_candidate),  # noqa: B008
    token: str = Depends(get_bearer_token),
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferralRequestCandidateRead:
    return await referrals.create_own(session, token, body.job_id, body.consent_acknowledgement)


@router.get(
    "",
    response_model=ReferralRequestCandidatePage,
    responses=_errors(401, 403, 422, 503),
    summary="List my referral requests, most recently changed first",
)
async def list_own(
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    session: Session = Depends(_candidate),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferralRequestCandidatePage:
    return await referrals.list_own(session, cursor, limit)


# Registered before /{request_id} so the path matches.
@router.get(
    "/by-job/{job_id}",
    response_model=ReferralRequestCandidateRead,
    responses=_errors(401, 403, 404, 422, 503),
    summary="My referral request for a job; 404 when I have none",
)
async def get_own_for_job(
    job_id: uuid.UUID,
    session: Session = Depends(_candidate),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferralRequestCandidateRead:
    return await referrals.get_own_for_job(session, job_id)


@router.get(
    "/{request_id}",
    response_model=ReferralRequestCandidateRead,
    responses=_errors(401, 403, 404, 422, 503),
    summary="Read one of my referral requests",
)
async def get_own(
    request_id: uuid.UUID,
    session: Session = Depends(_candidate),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferralRequestCandidateRead:
    return await referrals.get_own(session, request_id)


@router.get(
    "/{request_id}/history",
    response_model=list[ReferralHistoryCandidateRead],
    responses=_errors(401, 403, 404, 422, 503),
    summary="The status history of one of my referral requests",
)
async def own_history(
    request_id: uuid.UUID,
    session: Session = Depends(_candidate),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> list[ReferralHistoryCandidateRead]:
    return await referrals.own_history(session, request_id)
