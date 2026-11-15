"""Referrer_Standing internal contract, v1 (referrers-and-jobs Requirement 5).

Service-to-service only, authenticated by X-Internal-Api-Key, never routed
publicly. The key check is a route dependency, so a wrong key runs no lookup (5.6).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_referrer_service
from app.api.internal_accounts import require_internal_api_key
from app.schemas.errors import ErrorResponse
from app.schemas.referrer_standing import (
    ReferrerStandingBatchIn,
    ReferrerStandingBatchRead,
    ReferrerStandingRead,
)
from app.services.referrers import ReferrerService

router = APIRouter(dependencies=[Depends(require_internal_api_key)])

_errors: dict[int | str, dict[str, Any]] = {code: {"model": ErrorResponse} for code in (401, 404)}
_batch_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 422)
}


@router.get("/{account_id}/standing", response_model=ReferrerStandingRead, responses=_errors)
async def get_standing(
    account_id: uuid.UUID,
    referrers: ReferrerService = Depends(get_referrer_service),  # noqa: B008
) -> ReferrerStandingRead:
    """Standing of a Referrer account; ``approval_state`` is null with no profile.

    404 for an unknown account or one whose role is not Referrer.
    """
    return await referrers.standing(account_id=account_id)


@router.post("/standings", response_model=ReferrerStandingBatchRead, responses=_batch_errors)
async def get_standings(
    body: ReferrerStandingBatchIn,
    referrers: ReferrerService = Depends(get_referrer_service),  # noqa: B008
) -> ReferrerStandingBatchRead:
    """Standings of up to 100 accounts; unknown or non-Referrer ids are listed in ``not_found``."""
    return await referrers.standings(account_ids=body.account_ids)
