"""A Referrer's own profile (referrers-and-jobs Requirements 1, 2).

The routes take no account id, so a Referrer can never name another profile (2.2).
"""

from typing import Any

from fastapi import APIRouter, Depends, status

from app.api.deps import get_referrer_service, require_role
from app.models.enums import Role
from app.schemas.errors import ErrorResponse
from app.schemas.referrer import ReferrerProfileIn, ReferrerProfileSelf
from app.services.referrers import ReferrerService
from app.services.session import Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422)
}

# Router-level role check; ReferrerService re-checks the role independently.
referrer_only = require_role(Role.REFERRER)


@router.post(
    "/me/profile",
    response_model=ReferrerProfileSelf,
    status_code=status.HTTP_201_CREATED,
    responses=_errors,
)
async def submit_profile(
    body: ReferrerProfileIn,
    session: Session = Depends(referrer_only),  # noqa: B008
    referrers: ReferrerService = Depends(get_referrer_service),  # noqa: B008
) -> ReferrerProfileSelf:
    profile = await referrers.submit_profile(session=session, body=body)
    return ReferrerProfileSelf.model_validate(profile)


@router.get("/me/profile", response_model=ReferrerProfileSelf, responses=_errors)
async def read_profile(
    session: Session = Depends(referrer_only),  # noqa: B008
    referrers: ReferrerService = Depends(get_referrer_service),  # noqa: B008
) -> ReferrerProfileSelf:
    """404 when the Referrer has no profile yet, so the client shows the form (2.6)."""
    profile = await referrers.read_own(session=session)
    return ReferrerProfileSelf.model_validate(profile)


@router.put("/me/profile", response_model=ReferrerProfileSelf, responses=_errors)
async def update_profile(
    body: ReferrerProfileIn,
    session: Session = Depends(referrer_only),  # noqa: B008
    referrers: ReferrerService = Depends(get_referrer_service),  # noqa: B008
) -> ReferrerProfileSelf:
    profile = await referrers.update_own(session=session, body=body)
    return ReferrerProfileSelf.model_validate(profile)
