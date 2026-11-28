"""The Stop_Link (job-alerts 4.2, 4.5): turns alerts off with no sign-in.

POST only, so a mail scanner that fetches the link changes nothing; the stop
page posts the token once. Every failure gets the same 400 body, which says
nothing about any account.
"""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.deps import get_job_alert_setting_service
from app.schemas.job_alerts import StopIn, StopOut
from app.services.job_alert_settings import JobAlertSettingService, StopOutcome

router = APIRouter(tags=["job-alerts"])


@router.post(
    "/job-alerts/stop",
    response_model=StopOut,
    responses={status.HTTP_400_BAD_REQUEST: {"model": StopOut, "description": "invalid"}},
)
async def stop_job_alerts(
    body: StopIn,
    settings: JobAlertSettingService = Depends(get_job_alert_setting_service),  # noqa: B008
) -> StopOut | JSONResponse:
    outcome = await settings.stop(body.token)
    if outcome is StopOutcome.STOPPED:
        return StopOut(result="stopped")
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content=StopOut(result="invalid").model_dump(),
    )
