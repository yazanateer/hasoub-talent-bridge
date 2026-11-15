"""Internal contracts served to application-service (applications-external-flow).

Service-to-service only: every route requires the shared internal key in the
``X-Internal-Key`` header (401 otherwise, before anything runs). Production
ingress must not route ``/internal/*`` publicly, so no Candidate can reach a
Placement_Request or any application data here (10.9, 10.10).
"""

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.deps import (
    get_candidate_lookup_service,
    get_placement_integration_service,
    require_internal_key,
)
from app.schemas.application_integration import (
    CONTRACT_SEMANTICS,
    CandidateLookupIn,
    CandidateLookupItem,
    CandidateLookupOut,
    PlacementConflictOut,
    PlacementIn,
    PlacementOut,
)
from app.schemas.errors import ErrorResponse
from app.services.application_integration import (
    CandidateLookupService,
    PlacementCommand,
    PlacementIntegrationService,
    PlacementNotPossible,
)

router = APIRouter(dependencies=[Depends(require_internal_key)])

_errors: dict[int | str, dict[str, Any]] = {code: {"model": ErrorResponse} for code in (401, 422)}


@router.post(
    "/v1/applications/candidates/lookup",
    response_model=CandidateLookupOut,
    responses=_errors,
    summary="Record id, name and lifecycle state for up to 100 accounts",
    description=CONTRACT_SEMANTICS,
)
async def lookup_candidates(
    body: CandidateLookupIn,
    lookup: CandidateLookupService = Depends(get_candidate_lookup_service),  # noqa: B008
) -> CandidateLookupOut:
    result = await lookup.lookup(body.account_identifiers)
    return CandidateLookupOut(
        items=[
            CandidateLookupItem(
                account_identifier=item.account_identifier,
                record_id=item.record_id,
                full_name=item.full_name,
                lifecycle_state=item.lifecycle_state,
            )
            for item in result.items
        ],
        not_found=list(result.not_found),
    )


@router.post(
    "/v1/applications/placements",
    response_model=PlacementOut,
    responses={
        **_errors,
        404: {"model": ErrorResponse},
        409: {"model": PlacementConflictOut},
    },
    summary="Placement_Request: move a candidate from Approved_Active to Placed",
    description=CONTRACT_SEMANTICS,
)
async def place_candidate(
    body: PlacementIn,
    placements: PlacementIntegrationService = Depends(  # noqa: B008
        get_placement_integration_service
    ),
) -> PlacementOut | JSONResponse:
    try:
        result = await placements.place(
            PlacementCommand(
                account_identifier=body.account_identifier,
                application_id=body.application_id,
                actor_id=body.actor_id,
                idempotency_key=body.idempotency_key,
            )
        )
    except PlacementNotPossible as exc:
        # Contract v1: the 409 body is exactly {"current_state": ...}.
        conflict = PlacementConflictOut(current_state=exc.current_state)
        return JSONResponse(conflict.model_dump(mode="json"), status_code=409)
    return PlacementOut(
        lifecycle_state=result.lifecycle_state, already_placed=result.already_placed
    )
