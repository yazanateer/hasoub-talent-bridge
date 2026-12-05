"""The Referrer's Forwarded_Requests and their answer (referral-requests 8).

Referrer only (router-level), and every service method filters by the stored
Owning_Referrer, so a Referrer reaches only requests HL forwarded to them (8.1,
10.2). There is no Referrer route that lists, searches or reads Candidates,
Applications, unforwarded requests or any history (4.6, 8.15).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_referral_request_service, require_role
from app.models.enums import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ReferralStatus
from app.schemas.errors import ErrorResponse
from app.schemas.referral_referrer import (
    ReferralRequestReferrerRead,
    ReferralResponseIn,
    ReferrerReferralRequestPage,
)
from app.services.referral_requests import ReferralRequestService
from app.services.session import Role, Session

_referrer = require_role(Role.REFERRER)

router = APIRouter(dependencies=[Depends(_referrer)])


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


@router.get(
    "",
    response_model=ReferrerReferralRequestPage,
    responses=_errors(401, 403, 422, 503),
    summary="List the referral requests HL forwarded to me, newest first",
)
async def list_forwarded(
    status_: ReferralStatus | None = Query(default=None, alias="status"),  # noqa: B008
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    session: Session = Depends(_referrer),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferrerReferralRequestPage:
    return await referrals.list_referrer(session, status_, cursor, limit)


@router.get(
    "/{request_id}",
    response_model=ReferralRequestReferrerRead,
    responses=_errors(401, 403, 404, 422, 503),
    summary="Read one referral request HL forwarded to me",
)
async def get_forwarded(
    request_id: uuid.UUID,
    session: Session = Depends(_referrer),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferralRequestReferrerRead:
    return await referrals.get_referrer(session, request_id)


@router.post(
    "/{request_id}/respond",
    response_model=ReferralRequestReferrerRead,
    responses=_errors(401, 403, 404, 409, 422, 503),
    summary="Mark a forwarded referral request as referred, or decline it",
)
async def respond(
    request_id: uuid.UUID,
    body: ReferralResponseIn,
    session: Session = Depends(_referrer),  # noqa: B008
    referrals: ReferralRequestService = Depends(get_referral_request_service),  # noqa: B008
) -> ReferralRequestReferrerRead:
    return await referrals.respond_referrer(session, request_id, ReferralStatus(body.outcome))
