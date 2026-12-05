"""Request dependencies: the caller's session, role checks, the internal key,
the peer clients, the clock and the services.

Authentication runs before any role check (401 precedes 403), and the role check
is a router-level dependency that the services re-check independently (12.1).
"""

import hmac
from collections.abc import Awaitable, Callable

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
from app.clients.job import JobClient
from app.core.clock import Clock, utcnow
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.services.applications import ApplicationService
from app.services.applied_jobs import AppliedJobsService
from app.services.dashboard import ApplicationDashboardService
from app.services.errors import AuthenticationRequired, DependencyUnavailable, Forbidden
from app.services.referral_counts import ReferralCountService
from app.services.referral_notifications import EmailReferralNotifier, ReferralNotifier
from app.services.referral_requests import ReferralRequestService
from app.services.session import Role, Session
from app.worker.queue import Enqueue

_bearer = HTTPBearer(auto_error=False, description="Access token from identity-service")


def get_identity_client(request: Request) -> IdentityClient:
    client: IdentityClient = request.app.state.identity_client
    return client


def get_job_client(request: Request) -> JobClient:
    client: JobClient = request.app.state.job_client
    return client


def get_candidate_client(request: Request) -> CandidateClient:
    client: CandidateClient = request.app.state.candidate_client
    return client


def get_enqueue(request: Request) -> Enqueue:
    enqueue: Enqueue = request.app.state.queue.enqueue
    return enqueue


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
    unavailable; 403 for a role outside the three recognized values (12.3-12.7).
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
    """401 unless the header equals APPLICATION_INTERNAL_API_KEY (constant-time compare).

    A route dependency, so a wrong key reaches no handler and runs no lookup (11.7).
    """
    expected = settings.application_internal_api_key.encode("utf-8")
    presented = (x_internal_api_key or "").encode("utf-8")
    if not presented or not hmac.compare_digest(presented, expected):
        raise AuthenticationRequired("A valid internal API key is required.")


def get_application_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    jobs: JobClient = Depends(get_job_client),  # noqa: B008
    candidates: CandidateClient = Depends(get_candidate_client),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
    enqueue: Enqueue = Depends(get_enqueue),  # noqa: B008
) -> ApplicationService:
    return ApplicationService(db, jobs, candidates, clock, enqueue)


def get_dashboard_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    jobs: JobClient = Depends(get_job_client),  # noqa: B008
    candidates: CandidateClient = Depends(get_candidate_client),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ApplicationDashboardService:
    return ApplicationDashboardService(
        db, jobs, candidates, clock, settings.dashboard_application_attention_days
    )


def get_referral_count_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> ReferralCountService:
    return ReferralCountService(db)


def get_applied_jobs_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> AppliedJobsService:
    return AppliedJobsService(db)


def get_referral_notifier(
    request: Request,
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
    jobs: JobClient = Depends(get_job_client),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ReferralNotifier:
    """Referral emails go through the shared Email_Capability (the local sender in dev)."""
    return EmailReferralNotifier(
        request.app.state.email_engine,
        identity,
        jobs,
        link_base_url=settings.email_link_base_url,
    )


def get_referral_request_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    jobs: JobClient = Depends(get_job_client),  # noqa: B008
    candidates: CandidateClient = Depends(get_candidate_client),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
    notifier: ReferralNotifier = Depends(get_referral_notifier),  # noqa: B008
) -> ReferralRequestService:
    return ReferralRequestService(db, jobs, candidates, clock, notifier)
