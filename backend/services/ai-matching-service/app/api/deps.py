import hmac
from collections.abc import Awaitable, Callable

from fastapi import Depends, Header, Request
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
from app.services.parsing import ParseJobService
from app.services.queue import JobQueue
from app.services.session import Role, Session

_bearer = HTTPBearer(auto_error=False, description="Access token issued by identity-service")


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


def get_parse_job_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    queue: JobQueue = Depends(get_queue),  # noqa: B008
) -> ParseJobService:
    return ParseJobService(db, queue)


def get_artifact_erasure_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> ArtifactErasureService:
    return ArtifactErasureService(db)
