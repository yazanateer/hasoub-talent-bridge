"""HL_Admin External_Companies, Sources and Source_Approval (external-job-feed
Requirements 1, 2, 20, 21.1).

Router-level ``HL_Admin`` check; ExternalCompanyService re-checks it (20.4). There is
no endpoint that edits or deletes an audit entry or an approval (21.4); removing a
Source is a soft remove that keeps its record and history (1.9).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_external_company_service, require_role
from app.schemas.errors import ErrorResponse
from app.schemas.external_jobs import (
    ExternalCompanyCreateIn,
    ExternalCompanyOut,
    ExternalCompanyPatchIn,
    ExternalSourceCreateIn,
    ExternalSourceDetailOut,
    ExternalSourcePatchIn,
    SourceApprovalIn,
)
from app.services.external_companies import ExternalCompanyService
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422)
}

admin_only = require_role(Role.HL_ADMIN)
Service = ExternalCompanyService


@router.post(
    "", response_model=ExternalCompanyOut, status_code=status.HTTP_201_CREATED, responses=_errors
)
async def create_company(
    body: ExternalCompanyCreateIn,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> ExternalCompanyOut:
    """Create an External_Company with a display name (1.1)."""
    return await service.create_company(session=session, body=body)


@router.get("", response_model=list[ExternalCompanyOut], responses=_errors)
async def list_companies(
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> list[ExternalCompanyOut]:
    """Every External_Company with its Sources, their Enabled state and last run (1.4)."""
    return await service.list_companies(session=session)


@router.get("/{company_id}", response_model=ExternalCompanyOut, responses=_errors)
async def read_company(
    company_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> ExternalCompanyOut:
    return await service.read_company(session=session, company_id=company_id)


@router.patch("/{company_id}", response_model=ExternalCompanyOut, responses=_errors)
async def edit_company(
    company_id: uuid.UUID,
    body: ExternalCompanyPatchIn,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> ExternalCompanyOut:
    return await service.patch_company(session=session, company_id=company_id, body=body)


@router.post(
    "/{company_id}/sources",
    response_model=ExternalSourceDetailOut,
    status_code=status.HTTP_201_CREATED,
    responses=_errors,
)
async def create_source(
    company_id: uuid.UUID,
    body: ExternalSourceCreateIn,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> ExternalSourceDetailOut:
    """Add a Source; it is stored not Enabled until approved (1.2, 1.6-1.8)."""
    return await service.create_source(session=session, company_id=company_id, body=body)


@router.get(
    "/{company_id}/sources/{source_id}", response_model=ExternalSourceDetailOut, responses=_errors
)
async def read_source(
    company_id: uuid.UUID,
    source_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> ExternalSourceDetailOut:
    return await service.read_source(session=session, company_id=company_id, source_id=source_id)


@router.patch(
    "/{company_id}/sources/{source_id}", response_model=ExternalSourceDetailOut, responses=_errors
)
async def edit_source(
    company_id: uuid.UUID,
    source_id: uuid.UUID,
    body: ExternalSourcePatchIn,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> ExternalSourceDetailOut:
    """Edit the configuration; the Source is no longer Enabled until approved again (1.3)."""
    return await service.patch_source(
        session=session, company_id=company_id, source_id=source_id, body=body
    )


@router.delete(
    "/{company_id}/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=_errors,
)
async def remove_source(
    company_id: uuid.UUID,
    source_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> Response:
    """Remove a Source from the lists; its record, jobs and history stay (1.3, 1.9)."""
    await service.remove_source(session=session, company_id=company_id, source_id=source_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{company_id}/sources/{source_id}/approve",
    response_model=ExternalSourceDetailOut,
    responses=_errors,
)
async def approve_source(
    company_id: uuid.UUID,
    source_id: uuid.UUID,
    body: SourceApprovalIn,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> ExternalSourceDetailOut:
    """Approve with a basis note; the Source becomes Enabled (2.1, 2.2)."""
    return await service.approve_source(
        session=session, company_id=company_id, source_id=source_id, body=body
    )


@router.post(
    "/{company_id}/sources/{source_id}/disable",
    response_model=ExternalSourceDetailOut,
    responses=_errors,
)
async def disable_source(
    company_id: uuid.UUID,
    source_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> ExternalSourceDetailOut:
    """Stop reading the Source from the next run (1.5)."""
    return await service.disable_source(session=session, company_id=company_id, source_id=source_id)


@router.post(
    "/{company_id}/sources/{source_id}/enable",
    response_model=ExternalSourceDetailOut,
    responses=_errors,
)
async def enable_source(
    company_id: uuid.UUID,
    source_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    service: Service = Depends(get_external_company_service),  # noqa: B008
) -> ExternalSourceDetailOut:
    """Re-enable a disabled Source whose configuration is unchanged since approval."""
    return await service.enable_source(session=session, company_id=company_id, source_id=source_id)
