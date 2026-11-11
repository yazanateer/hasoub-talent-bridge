"""Deletion on request (candidate-file-and-admin-notes, Requirements 12 and 13).

``router`` (mounted under /candidates) holds the Candidate's own endpoints: the
target record is always derived from the session, never from the request (12.7).
``admin_router`` (mounted under /admin) lists, fulfils and retries.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.candidate_file import get_deletion_service
from app.api.deps import (
    get_ai_matching_client,
    get_clock,
    get_notifier,
    get_object_store,
    get_recipient_resolver,
    require_role,
)
from app.clients.ai_matching import AiMatchingClient
from app.clients.identity import RecipientResolver
from app.core.clock import Clock
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.models.enums import DeletionStatus
from app.schemas.deletion import DeletionRequestAdmin, DeletionRequestSelf
from app.schemas.errors import ErrorResponse
from app.services.deletion import DeletionService
from app.services.erasure import ErasureService
from app.services.notifications import Notifier
from app.services.object_storage import ObjectStore
from app.services.session import Role, Session

router = APIRouter()
admin_router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 502, 503)
}

candidate_only = require_role(Role.CANDIDATE)
admin_only = require_role(Role.HL_ADMIN)


def get_erasure_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    store: ObjectStore = Depends(get_object_store),  # noqa: B008
    ai_matching: AiMatchingClient = Depends(get_ai_matching_client),  # noqa: B008
    notifier: Notifier = Depends(get_notifier),  # noqa: B008
    # The notice locale is resolved with the acting admin's credentials, best effort.
    recipients: RecipientResolver = Depends(get_recipient_resolver),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> ErasureService:
    return ErasureService(
        db,
        settings=settings,
        store=store,
        ai_matching=ai_matching,
        notifier=notifier,
        recipients=recipients,
        clock=clock,
    )


@router.post(
    "/me/deletion-request",
    status_code=status.HTTP_201_CREATED,
    response_model=DeletionRequestSelf,
    responses=_errors,
)
async def request_deletion(
    session: Session = Depends(candidate_only),  # noqa: B008
    deletions: DeletionService = Depends(get_deletion_service),  # noqa: B008
) -> DeletionRequestSelf:
    return DeletionRequestSelf.model_validate(await deletions.request(session=session))


@router.post("/me/deletion-request/cancel", response_model=DeletionRequestSelf, responses=_errors)
async def cancel_deletion(
    session: Session = Depends(candidate_only),  # noqa: B008
    deletions: DeletionService = Depends(get_deletion_service),  # noqa: B008
) -> DeletionRequestSelf:
    return DeletionRequestSelf.model_validate(await deletions.cancel(session=session))


@admin_router.get(
    "/deletion-requests", response_model=list[DeletionRequestAdmin], responses=_errors
)
async def list_deletions(
    status: DeletionStatus | None = None,
    session: Session = Depends(admin_only),  # noqa: B008
    deletions: DeletionService = Depends(get_deletion_service),  # noqa: B008
) -> list[DeletionRequestAdmin]:
    found = await deletions.list(session=session, status=status)
    return [DeletionRequestAdmin.model_validate(request) for request in found]


@admin_router.post(
    "/deletion-requests/{request_id}/fulfil",
    response_model=DeletionRequestAdmin,
    responses=_errors,
)
async def fulfil(
    request_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    erasure: ErasureService = Depends(get_erasure_service),  # noqa: B008
) -> DeletionRequestAdmin:
    return DeletionRequestAdmin.model_validate(
        await erasure.fulfil(session=session, request_id=request_id)
    )


@admin_router.post(
    "/deletion-requests/{request_id}/retry",
    response_model=DeletionRequestAdmin,
    responses=_errors,
)
async def retry(
    request_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    erasure: ErasureService = Depends(get_erasure_service),  # noqa: B008
) -> DeletionRequestAdmin:
    return DeletionRequestAdmin.model_validate(
        await erasure.retry(session=session, request_id=request_id)
    )
