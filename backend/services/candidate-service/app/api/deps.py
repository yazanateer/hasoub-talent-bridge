from collections.abc import Awaitable, Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.ai_matching import AiMatchingClient
from app.clients.identity import (
    IdentityClient,
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    UnrecognizedRoleError,
)
from app.core.clock import Clock, utcnow
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.services.candidates import CandidateService
from app.services.cv import CvService
from app.services.errors import AuthenticationRequired, DependencyUnavailable, Forbidden
from app.services.meeting_outcomes import OutcomeService
from app.services.notifications import Notifier, NotifierFactory
from app.services.object_storage import ObjectStore
from app.services.scheduling import SchedulingService
from app.services.scheduling_notifications import SchedulingNotifier
from app.services.session import Role, Session

_bearer = HTTPBearer(auto_error=False, description="Access token issued by identity-service")


def get_identity_client(request: Request) -> IdentityClient:
    client: IdentityClient = request.app.state.identity_client
    return client


def get_notifier(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),  # noqa: B008
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
) -> Notifier:
    """This request's Notifier, bound to the caller's credentials for recipient lookup."""
    factory: NotifierFactory = request.app.state.notifier_factory
    return factory(identity, credentials.credentials if credentials else "")


def get_scheduling_notifier(request: Request) -> SchedulingNotifier:
    """The process-wide scheduling notifier; resolves recipients without a caller token."""
    notifier: SchedulingNotifier = request.app.state.scheduling_notifier
    return notifier


def get_object_store(request: Request) -> ObjectStore:
    store: ObjectStore = request.app.state.object_store
    return store


def get_ai_matching_client(request: Request) -> AiMatchingClient:
    client: AiMatchingClient = request.app.state.ai_matching_client
    return client


def get_clock() -> Clock:
    return utcnow


async def get_current_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),  # noqa: B008
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
) -> Session:
    """Resolve the caller through identity-service. Runs before every role check.

    401 without valid credentials, 503 when identity-service is unavailable, 403
    when it reports a role outside the three recognized values.
    """
    if credentials is None or not credentials.credentials:
        raise AuthenticationRequired()
    try:
        return await identity.resolve_session(credentials.credentials)
    except IdentityUnauthenticatedError as exc:
        raise AuthenticationRequired("The access token is invalid or has expired.") from exc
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


def get_candidate_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    notifier: Notifier = Depends(get_notifier),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> CandidateService:
    return CandidateService(db, notifier, settings, clock)


def get_cv_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    store: ObjectStore = Depends(get_object_store),  # noqa: B008
    ai_matching: AiMatchingClient = Depends(get_ai_matching_client),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> CvService:
    return CvService(db, settings, store, ai_matching, clock)


def get_scheduling_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    notifier: SchedulingNotifier = Depends(get_scheduling_notifier),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> SchedulingService:
    return SchedulingService(db, notifier, settings, clock)


def get_outcome_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
    notifier: SchedulingNotifier = Depends(get_scheduling_notifier),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> OutcomeService:
    return OutcomeService(db, candidates, notifier, clock)
