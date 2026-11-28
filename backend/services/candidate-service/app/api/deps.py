import hmac
from collections.abc import Awaitable, Callable

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.ai_matching import AiMatchingClient
from app.clients.application_activity import CandidateActivitySource
from app.clients.identity import (
    IdentityClient,
    IdentityRecipientResolver,
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    RecipientResolver,
    UnrecognizedRoleError,
)
from app.core.clock import Clock, utcnow
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.services.application_integration import (
    CandidateLookupService,
    PlacementIntegrationService,
)
from app.services.candidates import CandidateService
from app.services.cv import CvService
from app.services.dashboard import DashboardService
from app.services.errors import AuthenticationRequired, DependencyUnavailable, Forbidden
from app.services.matching_export import MatchingExportService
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


def get_recipient_resolver(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),  # noqa: B008
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
) -> RecipientResolver:
    """Resolves recipients with the caller's credentials, bound per request."""
    return IdentityRecipientResolver(identity, credentials.credentials if credentials else "")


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


def require_internal_key(
    x_internal_key: str | None = Header(default=None, alias="X-Internal-Key"),
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> None:
    """Service-to-service guard for the /internal/matching/* contract (matching-and-scoring).

    The caller (ai-matching-service) presents INTERNAL_SERVICE_KEY in the
    X-Internal-Key header. The comparison is constant-time; a missing or wrong key
    is 401, so nothing downstream runs. Production ingress must not route
    /internal/* publicly.
    """
    presented = x_internal_key or ""
    if not presented or not hmac.compare_digest(
        presented.encode("utf-8"), settings.internal_service_key.encode("utf-8")
    ):
        raise AuthenticationRequired("A valid internal service key is required.")


async def require_internal_caller(
    credential: str | None = Header(default=None, alias="X-Internal-Credential"),  # noqa: B008
    bearer: HTTPAuthorizationCredentials | None = Depends(_bearer),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> None:
    """Authorize an internal service on the AI_Notes_Contract (7.4, 7.5).

    Accepts only the configured INTERNAL_AI_NOTES_TOKEN; when it is unset or empty
    nobody is accepted. A user session of any Role may never use the contract, so
    a bearer token without the credential is 403; nothing valid at all is 401.
    Never calls identity-service.
    """
    token = settings.internal_ai_notes_token
    if token and credential is not None and hmac.compare_digest(credential, token):
        return
    if bearer is not None and bearer.credentials:
        raise Forbidden()
    raise AuthenticationRequired("A valid internal credential is required.")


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


def get_matching_export_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> MatchingExportService:
    return MatchingExportService(db, clock)


def get_candidate_lookup_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> CandidateLookupService:
    return CandidateLookupService(db)


def get_placement_integration_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> PlacementIntegrationService:
    return PlacementIntegrationService(db, clock)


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


def get_candidate_activity_source(request: Request) -> CandidateActivitySource:
    source: CandidateActivitySource = request.app.state.candidate_activity_source
    return source


def get_dashboard_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
    activity: CandidateActivitySource = Depends(get_candidate_activity_source),  # noqa: B008
) -> DashboardService:
    return DashboardService(
        db,
        clock=clock,
        tz=settings.business_tz,
        inactive_days=settings.dashboard_candidate_inactive_days,
        activity=activity,
    )
