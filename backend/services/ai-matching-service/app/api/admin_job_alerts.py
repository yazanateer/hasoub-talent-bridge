"""HL_Admin's view of a Candidate's job alerts (job-alerts 6.1, 6.2).

Read only: there is no route that changes another account's setting. The role
is checked here and again in the service (NFR 2.1).
"""

from fastapi import APIRouter, Depends, Path, status

from app.api.deps import get_job_alert_setting_service, require_role
from app.schemas.errors import ErrorResponse
from app.schemas.job_alerts import JobAlertSettingAdmin
from app.services.job_alert_settings import JobAlertSettingService
from app.services.session import Role, Session

router = APIRouter(prefix="/admin/job-alerts", tags=["job-alerts"])
_admin = require_role(Role.HL_ADMIN)


@router.get(
    "/candidates/{record_id}",
    response_model=JobAlertSettingAdmin,
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse}},
)
async def candidate_alerts(
    record_id: str = Path(min_length=1, max_length=64),
    session: Session = Depends(_admin),  # noqa: B008
    settings: JobAlertSettingService = Depends(get_job_alert_setting_service),  # noqa: B008
) -> JobAlertSettingAdmin:
    found = await settings.get_for_admin(session, record_id)
    return JobAlertSettingAdmin(enabled=found.enabled, last_sent_at=found.last_sent_at)
