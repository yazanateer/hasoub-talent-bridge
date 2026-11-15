"""HL_Admin referrer approval queue and decisions (referrers-and-jobs Requirement 4)."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_referrer_service, require_role
from app.models.enums import Role
from app.schemas.errors import ErrorResponse
from app.schemas.referrer import ReferrerDeclineIn, ReferrerProfileAdmin
from app.services.referrers import ReferrerService
from app.services.session import Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422)
}

# Router-level role check; ReferrerService re-checks the role independently.
admin_only = require_role(Role.HL_ADMIN)


@router.get("/queue", response_model=list[ReferrerProfileAdmin], responses=_errors)
async def approval_queue(
    session: Session = Depends(admin_only),  # noqa: B008
    referrers: ReferrerService = Depends(get_referrer_service),  # noqa: B008
) -> list[ReferrerProfileAdmin]:
    """Every Pending_Approval profile, oldest first; empty when none (4.1)."""
    return await referrers.approval_queue(actor=session)


@router.get("/{account_id}", response_model=ReferrerProfileAdmin, responses=_errors)
async def read_referrer(
    account_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    referrers: ReferrerService = Depends(get_referrer_service),  # noqa: B008
) -> ReferrerProfileAdmin:
    return await referrers.read_for_admin(actor=session, account_id=account_id)


@router.post("/{account_id}/approve", response_model=ReferrerProfileAdmin, responses=_errors)
async def approve_referrer(
    account_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    referrers: ReferrerService = Depends(get_referrer_service),  # noqa: B008
) -> ReferrerProfileAdmin:
    return await referrers.approve(actor=session, account_id=account_id)


@router.post("/{account_id}/decline", response_model=ReferrerProfileAdmin, responses=_errors)
async def decline_referrer(
    account_id: uuid.UUID,
    body: ReferrerDeclineIn,
    session: Session = Depends(admin_only),  # noqa: B008
    referrers: ReferrerService = Depends(get_referrer_service),  # noqa: B008
) -> ReferrerProfileAdmin:
    return await referrers.decline(actor=session, account_id=account_id, message=body.message)
