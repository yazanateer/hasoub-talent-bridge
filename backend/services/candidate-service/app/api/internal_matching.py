"""Internal matching contract served to ai-matching-service (matching-and-scoring).

Service-to-service only: every route requires the shared internal key in the
``X-Internal-Key`` header (401 otherwise, before anything runs). Production
ingress must not route ``/internal/*`` publicly. C1 exports current profiles
without contact fields, C2 the AI-usable notes, C6 accepts the override event.
"""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_matching_export_service, require_internal_key
from app.schemas.errors import ErrorResponse
from app.schemas.matching_export import (
    EligibleProfileOut,
    EligibleProfilePageOut,
    NotesOut,
    TimelineEventIn,
)
from app.services.errors import NotFound
from app.services.matching_export import MAX_PAGE_SIZE, MatchingExportService, OverrideEvent

router = APIRouter(dependencies=[Depends(require_internal_key)])

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 404, 422)
}


@router.get("/matching/profiles", response_model=EligibleProfilePageOut, responses=_errors)
async def list_profiles(
    since: datetime | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 100,
    export: MatchingExportService = Depends(get_matching_export_service),  # noqa: B008
) -> EligibleProfilePageOut:
    page = await export.list_eligible(since=since, cursor=cursor, limit=limit)
    return EligibleProfilePageOut.model_validate(page)


@router.get("/matching/profiles/{record_id}", response_model=EligibleProfileOut, responses=_errors)
async def get_profile(
    record_id: uuid.UUID,
    export: MatchingExportService = Depends(get_matching_export_service),  # noqa: B008
) -> EligibleProfileOut:
    profile = await export.get_eligible(record_id=record_id)
    if profile is None:
        raise NotFound("No current candidate record exists for this identifier.")
    return EligibleProfileOut.model_validate(profile)


@router.get("/matching/notes", response_model=NotesOut, responses=_errors)
async def get_notes(
    record_id: uuid.UUID,
    export: MatchingExportService = Depends(get_matching_export_service),  # noqa: B008
) -> NotesOut:
    # The tier is fixed in the service's query; there is nothing to request here (6.1).
    return NotesOut.model_validate(await export.ai_usable_notes(record_id=record_id))


@router.post("/matching/timeline-events", status_code=status.HTTP_204_NO_CONTENT, responses=_errors)
async def append_timeline_event(
    body: TimelineEventIn,
    export: MatchingExportService = Depends(get_matching_export_service),  # noqa: B008
) -> Response:
    # Idempotent on idempotency_key: a repeated delivery is a 204 no-op (C6).
    await export.append_override_event(
        event=OverrideEvent(
            record_id=body.record_id,
            actor_id=body.actor_id,
            idempotency_key=body.idempotency_key,
            detail=body.detail,
        )
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
