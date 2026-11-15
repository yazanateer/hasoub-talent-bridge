"""Referral_Count_Contract, v1 (applications-external-flow Requirement 11).

Service-to-service only: authenticated by ``X-Internal-Api-Key`` and never routed
publicly, so no Candidate or Referrer can reach it (11.10). The key dependency
runs before the handler, so a missing or wrong key executes no read (11.7).
Answering calls no other service (13.9).
"""

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_referral_count_service, require_internal_api_key
from app.schemas.contract import CONTRACT_SEMANTICS, ReferralCountsIn, ReferralCountsRead
from app.schemas.errors import ErrorResponse
from app.services.referral_counts import ReferralCountService

router = APIRouter(dependencies=[Depends(require_internal_api_key)])

_errors: dict[int | str, dict[str, Any]] = {code: {"model": ErrorResponse} for code in (401, 422)}


@router.post(
    "",
    response_model=ReferralCountsRead,
    responses=_errors,
    summary="Referral counts for up to 100 jobs (read-only; POST only because it carries a body)",
    description=CONTRACT_SEMANTICS,
)
async def read_referral_counts(
    body: ReferralCountsIn,
    counts: ReferralCountService = Depends(get_referral_count_service),  # noqa: B008
) -> ReferralCountsRead:
    return ReferralCountsRead(counts=await counts.counts(body.job_ids))
