"""Request dependencies: the caller's session, role checks, the internal key,
the peer clients, the clock and the per-audience services.

Authentication runs before any role check (401 precedes 403), and the role check
is a router-level dependency that the services re-check independently (16.1).
"""

import hmac
from collections.abc import Awaitable, Callable
from zoneinfo import ZoneInfo

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import CandidateClient
from app.clients.identity import (
    IdentityClient,
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    UnrecognizedRoleError,
)
from app.clients.job_application_counts import JobApplicationCountSource
from app.clients.referral_counts import ReferralCountSource
from app.core.clock import Clock, utcnow
from app.core.config import Settings, get_settings
from app.db.session import get_session, get_sessionmaker
from app.services.admin_jobs import AdminJobService
from app.services.candidate_jobs import CandidateJobService
from app.services.contract_jobs import ContractJobService
from app.services.dashboard import JobDashboardService
from app.services.errors import AuthenticationRequired, DependencyUnavailable, Forbidden
from app.services.external_companies import ExternalCompanyService
from app.services.ingestion_admin import IngestionRunReadService, ManualIngestionTrigger
from app.services.public_jobs import PublicJobService
from app.services.referrer_jobs import ReferrerJobService
from app.services.review_queue import ReviewQueueService
from app.services.session import Role, Session

_bearer = HTTPBearer(auto_error=False, description="Access token from identity-service")


def get_identity_client(request: Request) -> IdentityClient:
    client: IdentityClient = request.app.state.identity_client
    return client


def get_candidate_client(request: Request) -> CandidateClient:
    client: CandidateClient = request.app.state.candidate_client
    return client


def get_referral_count_source(request: Request) -> ReferralCountSource:
    source: ReferralCountSource = request.app.state.referral_count_source
    return source


def get_clock() -> Clock:
    return utcnow


def get_bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),  # noqa: B008
) -> str:
    if credentials is None or not credentials.credentials:
        raise AuthenticationRequired()
    return credentials.credentials


async def get_current_session(
    token: str = Depends(get_bearer_token),
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
) -> Session:
    """Resolve the caller through identity's ``/auth/me``; never from client-supplied values.

    401 for an invalid, expired or Disabled session; 503 when identity is
    unavailable; 403 for a role outside the three recognized values (17.9).
    """
    try:
        return await identity.resolve_session(token)
    except IdentityUnauthenticatedError as exc:
        raise AuthenticationRequired() from exc
    except IdentityUnavailableError as exc:
        raise DependencyUnavailable() from exc
    except UnrecognizedRoleError as exc:
        raise Forbidden() from exc


def require_role(*allowed: Role) -> Callable[..., Awaitable[Session]]:
    """Router-level role check. Depends on get_current_session, so 401 precedes 403."""
    permitted = frozenset(allowed)

    async def check(session: Session = Depends(get_current_session)) -> Session:  # noqa: B008
        if session.role not in permitted:
            raise Forbidden()
        return session

    return check


def require_internal_api_key(
    x_internal_api_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> None:
    """401 unless the header equals JOB_INTERNAL_API_KEY (constant-time compare).

    A route dependency, so a wrong key reaches no handler and runs no lookup (12.1).
    """
    expected = settings.job_internal_api_key.encode("utf-8")
    presented = (x_internal_api_key or "").encode("utf-8")
    if not presented or not hmac.compare_digest(presented, expected):
        raise AuthenticationRequired("A valid internal API key is required.")


def get_admin_job_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> AdminJobService:
    return AdminJobService(db, identity, clock)


def get_referrer_job_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
    counts: ReferralCountSource = Depends(get_referral_count_source),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ReferrerJobService:
    return ReferrerJobService(
        db,
        identity,
        counts,
        clock,
        count_timeout_seconds=settings.referral_count_timeout_seconds,
    )


def get_public_job_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> PublicJobService:
    return PublicJobService(db, clock)


def get_candidate_job_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    candidate: CandidateClient = Depends(get_candidate_client),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> CandidateJobService:
    return CandidateJobService(db, candidate, clock)


def get_contract_job_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> ContractJobService:
    return ContractJobService(db, clock)


def get_job_application_count_source(request: Request) -> JobApplicationCountSource:
    source: JobApplicationCountSource = request.app.state.job_application_count_source
    return source


def get_job_dashboard_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
    counts: JobApplicationCountSource = Depends(get_job_application_count_source),  # noqa: B008
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
) -> JobDashboardService:
    return JobDashboardService(
        db,
        clock=clock,
        tz=ZoneInfo(settings.business_day_timezone.strip()),
        no_interest_days=settings.dashboard_job_no_interest_days,
        expiring_days=settings.dashboard_job_expiring_days,
        counts=counts,
        identity=identity,
    )


def get_external_company_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> ExternalCompanyService:
    """external-job-feed 13.2: companies, Sources and Source_Approval."""
    return ExternalCompanyService(
        db,
        app_env=settings.app_env,
        min_interval_hours=settings.external_job_min_interval_hours,
        clock=clock,
    )


def get_review_queue_service(
    request: Request,
    db: AsyncSession = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> ReviewQueueService:
    """external-job-feed 14.4: the Review_Queue; a manual retry normalizes through the
    same IngestionService the runs use."""
    ingestion = getattr(request.app.state, "ingestion_service", None)
    return ReviewQueueService(
        db,
        open_ended_expiry_days=settings.external_job_open_ended_expiry_days,
        max_normalization_attempts=settings.external_job_normalization_max_attempts,
        normalizer=ingestion.normalize_version if ingestion is not None else None,
        clock=clock,
    )


def get_ingestion_run_read_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> IngestionRunReadService:
    return IngestionRunReadService(db)


def get_manual_ingestion_trigger(
    request: Request,
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ManualIngestionTrigger:
    """external-job-feed 15.1: the background tasks are kept on the app so they are
    not garbage-collected while they run."""
    state = request.app.state
    if not hasattr(state, "ingestion_tasks"):
        state.ingestion_tasks = set()
    return ManualIngestionTrigger(
        enabled=settings.external_job_manual_trigger,
        sessions=get_sessionmaker(),
        ingestion=state.ingestion_service,
        tasks=state.ingestion_tasks,
    )
