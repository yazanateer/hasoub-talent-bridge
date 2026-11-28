"""A Candidate's own Alert_Setting (job-alerts 4.1, 4.3, 4.4, 6.3).

No path or body names an account: the setting is always the caller's own, taken
from the session. The role is checked here and again in the service (NFR 2.1).
"""

from fastapi import APIRouter, Depends, status

from app.api.deps import get_job_alert_setting_service, require_role
from app.schemas.errors import ErrorResponse
from app.schemas.job_alerts import JobAlertSettingIn, JobAlertSettingSelf
from app.services.job_alert_settings import JobAlertSettingService
from app.services.session import Role, Session

router = APIRouter(prefix="/candidate/job-alerts", tags=["job-alerts"])
_candidate = require_role(Role.CANDIDATE)


@router.get("/setting", response_model=JobAlertSettingSelf)
async def own_setting(
    session: Session = Depends(_candidate),  # noqa: B008
    settings: JobAlertSettingService = Depends(get_job_alert_setting_service),  # noqa: B008
) -> JobAlertSettingSelf:
    """On or off; on when never chosen (4.6)."""
    own = await settings.get_own(session)
    return JobAlertSettingSelf(enabled=own.enabled)


@router.put(
    "/setting",
    response_model=JobAlertSettingSelf,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "No candidate record yet (no confirmed CV).",
        }
    },
)
async def change_own_setting(
    body: JobAlertSettingIn,
    session: Session = Depends(_candidate),  # noqa: B008
    settings: JobAlertSettingService = Depends(get_job_alert_setting_service),  # noqa: B008
) -> JobAlertSettingSelf:
    """Off stops alerts from the next run (4.3); on again skips what matched meanwhile (4.4)."""
    own = await settings.set_own(session, body.enabled)
    return JobAlertSettingSelf(enabled=own.enabled)
