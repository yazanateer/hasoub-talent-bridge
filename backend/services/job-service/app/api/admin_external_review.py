"""HL_Admin Review_Queue, review detail and decisions (external-job-feed Requirements
10.12, 15, 16, 17, 20).

Router-level ``HL_Admin`` check; ReviewQueueService re-checks it (20.4). A Review_Item
id is the id of the External_Job_Version under review. There is no endpoint that
edits or deletes a decision or a history entry (21.4).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_review_queue_service, require_role
from app.models.enums import DuplicateStrength, Provider, ReviewKind
from app.schemas.common import Page
from app.schemas.errors import ErrorResponse
from app.schemas.external_jobs import (
    NeedsProcessingItemOut,
    ReviewApproveIn,
    ReviewCountOut,
    ReviewItemDetailOut,
    ReviewItemListOut,
    ReviewRejectIn,
)
from app.services.review_queue import ReviewFilters, ReviewPageRequest, ReviewQueueService
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422)
}

admin_only = require_role(Role.HL_ADMIN)
Service = ReviewQueueService


@router.get("", response_model=Page[ReviewItemListOut], responses=_errors)
async def list_queue(
    company_id: uuid.UUID | None = None,
    provider: Provider | None = None,
    source_id: uuid.UUID | None = None,
    kind: ReviewKind | None = None,
    duplicate_strength: DuplicateStrength | None = None,
    has_warnings: bool | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=500),
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_review_queue_service),  # noqa: B008
) -> Page[ReviewItemListOut]:
    """Review_Items oldest first, in pages, with filters (15.1, 15.2)."""
    return await service.list_queue(
        session=session,
        filters=ReviewFilters(
            company_id=company_id,
            provider=provider,
            source_id=source_id,
            kind=kind,
            duplicate_strength=duplicate_strength,
            has_warnings=has_warnings,
        ),
        page=ReviewPageRequest(limit=limit, cursor=cursor),
    )


@router.get("/count", response_model=ReviewCountOut, responses=_errors)
async def queue_count(
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_review_queue_service),  # noqa: B008
) -> ReviewCountOut:
    """The number of Review_Items, for the navigation badge (15.5)."""
    return await service.count(session=session)


@router.get("/needs-processing", response_model=list[NeedsProcessingItemOut], responses=_errors)
async def needs_processing(
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_review_queue_service),  # noqa: B008
) -> list[NeedsProcessingItemOut]:
    """Versions whose Normalization is Pending or Failed, kept out of the queue (10.12)."""
    return await service.needs_processing(session=session)


@router.get("/{review_item_id}", response_model=ReviewItemDetailOut, responses=_errors)
async def read_item(
    review_item_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_review_queue_service),  # noqa: B008
) -> ReviewItemDetailOut:
    return await service.read(session=session, review_item_id=review_item_id)


@router.post("/{review_item_id}/approve", response_model=ReviewItemDetailOut, responses=_errors)
async def approve_item(
    review_item_id: uuid.UUID,
    body: ReviewApproveIn,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_review_queue_service),  # noqa: B008
) -> ReviewItemDetailOut:
    """Approve: create the HL-posted Job, or update the Linked_Job of a change review (16)."""
    return await service.approve(session=session, review_item_id=review_item_id, body=body)


@router.post("/{review_item_id}/reject", response_model=ReviewItemDetailOut, responses=_errors)
async def reject_item(
    review_item_id: uuid.UUID,
    body: ReviewRejectIn,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_review_queue_service),  # noqa: B008
) -> ReviewItemDetailOut:
    """Reject with a reason code and an optional note (17.1, 17.2)."""
    return await service.reject(session=session, review_item_id=review_item_id, body=body)


@router.post("/{review_item_id}/retry", response_model=ReviewItemDetailOut, responses=_errors)
async def retry_item(
    review_item_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_review_queue_service),  # noqa: B008
) -> ReviewItemDetailOut:
    """Run Normalization again for a version that failed (10.11, 10.12)."""
    return await service.retry_normalization(session=session, review_item_id=review_item_id)
