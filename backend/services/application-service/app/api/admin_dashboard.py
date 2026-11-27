"""HL_Admin dashboard reads owned by application-service
(admin-dashboard-and-analytics 2.1, 2.5, 2.7, 6.2, 7.1-7.4).

HL_Admin only (router-level); the service re-checks the role. Read-only: there
is no write route here (2.9).
"""

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_dashboard_service, require_role
from app.schemas.dashboard import ApplicationAttentionItem, ApplicationStatusCounts
from app.schemas.errors import ErrorResponse
from app.services.dashboard import ApplicationDashboardService
from app.services.session import Role, Session

_admin = require_role(Role.HL_ADMIN)

router = APIRouter(dependencies=[Depends(_admin)])


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


@router.get(
    "/attention/applications",
    response_model=list[ApplicationAttentionItem],
    responses=_errors(401, 403, 503),
    summary="Applications whose status has not changed for the attention threshold",
)
async def attention_applications(
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: ApplicationDashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> list[ApplicationAttentionItem]:
    return await dashboard.attention_applications(session=session)


@router.get(
    "/analytics/applications",
    response_model=ApplicationStatusCounts,
    responses=_errors(401, 403, 503),
    summary="Applications per status, with Stale apart",
)
async def application_status_counts(
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: ApplicationDashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> ApplicationStatusCounts:
    return await dashboard.status_counts(session=session)
