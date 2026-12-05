"""HL_Admin Ingestion_Runs and the manual trigger (external-job-feed Requirements 5.4,
6.2-6.5, 7.9, 20).

Router-level ``HL_Admin`` check; the services re-check it (20.4). ``POST`` is the only
web request that starts a run (5.4); it answers 404 while
EXTERNAL_JOB_MANUAL_TRIGGER is false (6.3) and 409 naming the active run while one
is in progress (6.5).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status

from app.api.deps import (
    get_ingestion_run_read_service,
    get_manual_ingestion_trigger,
    require_role,
)
from app.core.config import Settings, get_settings
from app.schemas.errors import ErrorResponse
from app.schemas.external_jobs import (
    IngestionRunAcceptedOut,
    IngestionRunDetailOut,
    IngestionRunOut,
    IngestionRunTriggerIn,
    ManualTriggerStateOut,
)
from app.services.ingestion_admin import IngestionRunReadService, ManualIngestionTrigger
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422)
}

admin_only = require_role(Role.HL_ADMIN)


@router.get("", response_model=list[IngestionRunOut], responses=_errors)
async def list_runs(
    session: Session = Depends(admin_only),  # noqa: B008
    runs: IngestionRunReadService = Depends(get_ingestion_run_read_service),  # noqa: B008
) -> list[IngestionRunOut]:
    """Ingestion_Runs, newest first (7.9)."""
    return await runs.list_runs(session=session)


@router.get("/trigger", response_model=ManualTriggerStateOut, responses=_errors)
async def trigger_state(
    session: Session = Depends(admin_only),  # noqa: B008
    runs: IngestionRunReadService = Depends(get_ingestion_run_read_service),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ManualTriggerStateOut:
    """Whether "Run now" is offered, and the run in progress (6.2, 6.3)."""
    return await runs.trigger_state(session=session, enabled=settings.external_job_manual_trigger)


@router.get("/{run_id}", response_model=IngestionRunDetailOut, responses=_errors)
async def read_run(
    run_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    runs: IngestionRunReadService = Depends(get_ingestion_run_read_service),  # noqa: B008
) -> IngestionRunDetailOut:
    """One run with its Source_Runs (7.9)."""
    return await runs.read_run(session=session, run_id=run_id)


@router.post(
    "",
    response_model=IngestionRunAcceptedOut,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_errors,
)
async def start_run(
    body: IngestionRunTriggerIn,
    session: Session = Depends(admin_only),  # noqa: B008
    trigger: ManualIngestionTrigger = Depends(get_manual_ingestion_trigger),  # noqa: B008
) -> IngestionRunAcceptedOut:
    """Start a run for every Enabled Source or one Source; answers with its id at once
    and runs in the background (6.2, 6.4)."""
    return await trigger.start(session=session, source_id=body.source_id)
