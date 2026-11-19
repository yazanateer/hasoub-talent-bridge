"""Shared pieces of the Referrer_Thread routers (threads Requirements 9, 20).

Request bodies are raw JSON, validated by the service after the role, standing
and object checks, so a not-found result never depends on the body (20.14);
each route still publishes its request schema in OpenAPI (20.1).
"""

from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock, get_identity_client
from app.clients.identity import IdentityClient
from app.core.clock import Clock
from app.db.session import get_session
from app.schemas.errors import ErrorResponse
from app.schemas.referrer_thread import MessageIn, ThreadStartIn
from app.services.errors import OperationNotSupported
from app.services.referrer_threads import AfterCommit, ReferrerThreadService
from app.services.session import Session

ERRORS: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 405, 422, 503)
}


def request_body(model: type[ThreadStartIn] | type[MessageIn]) -> dict[str, Any]:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


def get_thread_after_commit(request: Request) -> AfterCommit | None:
    after: AfterCommit | None = getattr(request.app.state, "thread_after_commit", None)
    return after


def get_referrer_thread_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    identity: IdentityClient = Depends(get_identity_client),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
    after_commit: AfterCommit | None = Depends(get_thread_after_commit),  # noqa: B008
) -> ReferrerThreadService:
    return ReferrerThreadService(db, identity, clock, after_commit=after_commit)


def add_immutable_routes(
    router: APIRouter,
    role_check: Callable[..., Awaitable[Session]],
    prefix: str,
    paths: tuple[tuple[str, str], ...],
) -> None:
    """PUT, PATCH and DELETE: 405 after authorization (11.4, 11.6), one route per
    method with its own operation id."""

    async def not_supported(_: Session = Depends(role_check)) -> None:  # noqa: B008
        raise OperationNotSupported()

    for path, what in paths:
        for method in ("PUT", "PATCH", "DELETE"):
            router.add_api_route(
                path,
                not_supported,
                methods=[method],
                status_code=405,
                responses=ERRORS,
                operation_id=f"{prefix}_{method.lower()}_{what}_not_supported",
                summary=f"{method} {what}: not supported",
            )
