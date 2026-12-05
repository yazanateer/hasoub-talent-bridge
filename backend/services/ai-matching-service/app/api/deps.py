import hmac
from collections.abc import Awaitable, Callable

from fastapi import Depends, Header, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.identity import (
    IdentityClient,
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    UnrecognizedRoleError,
)
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.services.erasure import ArtifactErasureService
from app.services.errors import AuthenticationRequired, DependencyUnavailable, Forbidden
from app.services.guidance import GuidanceService
from app.services.insights.candidate import SkillInsightService
from app.services.insights.community import CommunityStatsService
from app.services.insights.course_links import CourseLinkService
from app.services.job_alert_settings import JobAlertSettingService
from app.services.matching import MatchService
from app.services.model_client import DEFAULT_LANGUAGE, LANGUAGES, Lang
from app.services.parsing import ParseJobService
from app.services.queue import JobQueue
from app.services.search import SearchService
from app.services.session import Role, Session
from app.services.shortlist import ShortlistService
from app.services.tasks import MatchTaskService
from app.wiring import (
    MatchingPeers,
    community_stats,
    course_links,
    guidance_service,
    job_alert_settings,
    match_service,
    search_service,
    shortlist_service,
    skill_insights,
    task_service,
)

_bearer = HTTPBearer(auto_error=False, description="Access token issued by identity-service")
# The same scheme for a route that also forwards the caller's token (the Assistant).
bearer = _bearer


def get_queue(request: Request) -> JobQueue:
    queue: JobQueue = request.app.state.queue
    return queue


def get_identity_client(request: Request) -> IdentityClient:
    client: IdentityClient = request.app.state.identity_client
    return client


async def get_current_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),  # noqa: B008
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
) -> Session:
    """Resolve the caller through identity-service. Runs before every role check.

    401 without valid credentials, 503 when identity-service is unavailable, 403
    when it reports a role outside the three recognized values (NFR 1.1).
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
    """Router-level role check. Depends on get_current_session, so 401 precedes 403.

    The services apply the row-level rule again on their own; this is never the
    only guard (NFR 1.1).
    """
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
    """Service-to-service guard for the /internal/*-events routes (matching-and-scoring).

    The caller (candidate-service, later job-service) presents INTERNAL_SERVICE_KEY
    in the X-Internal-Key header. The comparison is constant-time; a missing or
    wrong key is 401, so nothing downstream runs. Production ingress must not
    route /internal/* publicly.
    """
    presented = x_internal_key or ""
    if not presented or not hmac.compare_digest(
        presented.encode("utf-8"), settings.internal_service_key.encode("utf-8")
    ):
        raise AuthenticationRequired("A valid internal service key is required.")


def require_job_normalization_key(
    x_internal_api_key: str | None = Header(default=None, alias="X-Internal-Api-Key"),
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> None:
    """Guard for POST /internal/v1/jobs/normalize (external-job-feed 10.2, 20.6).

    job-service presents JOB_NORMALIZATION_INTERNAL_API_KEY in X-Internal-Api-Key.
    Constant-time comparison; a missing or wrong key is 401 and no model call runs.
    The key is distinct from INTERNAL_SERVICE_KEY.
    """
    presented = x_internal_api_key or ""
    expected = settings.job_normalization_internal_api_key
    if not presented or not hmac.compare_digest(
        presented.encode("utf-8"), expected.encode("utf-8")
    ):
        raise AuthenticationRequired("A valid internal service key is required.")


def get_parse_job_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    queue: JobQueue = Depends(get_queue),  # noqa: B008
) -> ParseJobService:
    return ParseJobService(db, queue)


def get_artifact_erasure_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> ArtifactErasureService:
    return ArtifactErasureService(db)


def get_matching_peers(request: Request) -> MatchingPeers:
    peers: MatchingPeers = request.app.state.matching
    return peers


def choose_language(lang: str | None, accept_language: str | None) -> Lang:
    """The language of an answer: ``?lang=``, else the browser's first supported one, else English.

    The three supported languages are written the same in both places; a region
    or quality suffix (``ar-IL;q=0.8``) is ignored.
    """
    candidates = [lang] if lang else []
    for part in (accept_language or "").split(","):
        candidates.append(part.split(";")[0])
    for candidate in candidates:
        primary = (candidate or "").strip().lower().split("-")[0]
        for supported in LANGUAGES:
            if primary == supported:
                return supported
    return DEFAULT_LANGUAGE


def get_language(
    request: Request,
    lang: str | None = Query(default=None, max_length=16),  # noqa: B008
) -> Lang:
    return choose_language(lang, request.headers.get("Accept-Language"))


def get_match_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    peers: MatchingPeers = Depends(get_matching_peers),  # noqa: B008
) -> MatchService:
    return match_service(db, peers)


def get_guidance_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    peers: MatchingPeers = Depends(get_matching_peers),  # noqa: B008
) -> GuidanceService:
    return guidance_service(db, peers)


def get_search_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    peers: MatchingPeers = Depends(get_matching_peers),  # noqa: B008
) -> SearchService:
    return search_service(db, peers)


def get_shortlist_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    peers: MatchingPeers = Depends(get_matching_peers),  # noqa: B008
) -> ShortlistService:
    return shortlist_service(db, peers)


def get_task_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    peers: MatchingPeers = Depends(get_matching_peers),  # noqa: B008
) -> MatchTaskService:
    return task_service(db, peers)


def get_skill_insight_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    peers: MatchingPeers = Depends(get_matching_peers),  # noqa: B008
) -> SkillInsightService:
    return skill_insights(db, peers)


def get_community_stats(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    peers: MatchingPeers = Depends(get_matching_peers),  # noqa: B008
) -> CommunityStatsService:
    return community_stats(db, peers)


def get_course_link_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> CourseLinkService:
    return course_links(db)


def get_job_alert_setting_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> JobAlertSettingService:
    return job_alert_settings(db, settings)
