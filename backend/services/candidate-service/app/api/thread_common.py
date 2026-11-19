"""Shared pieces of the Candidate_Thread routers (threads Requirement 20).

Request bodies are taken as raw JSON and validated by the service after the
addressed object is found, so a not-found result never depends on the body
(20.14). Each route still publishes its request schema in OpenAPI (20.1).
"""

from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock
from app.core.clock import Clock
from app.db.session import get_session
from app.schemas.errors import ErrorResponse
from app.schemas.thread import MessageIn, ThreadStartIn
from app.services.errors import OperationNotSupported
from app.services.session import Session
from app.services.threads import AfterCommit, ThreadHooks, ThreadService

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


def get_thread_hooks(request: Request) -> ThreadHooks:
    hooks: ThreadHooks | None = getattr(request.app.state, "thread_hooks", None)
    return hooks if hooks is not None else ThreadHooks()


def get_thread_after_commit(request: Request) -> AfterCommit | None:
    after: AfterCommit | None = getattr(request.app.state, "thread_after_commit", None)
    return after


def get_thread_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
    hooks: ThreadHooks = Depends(get_thread_hooks),  # noqa: B008
    after_commit: AfterCommit | None = Depends(get_thread_after_commit),  # noqa: B008
) -> ThreadService:
    return ThreadService(db, clock, after_commit=after_commit, hooks=hooks)


def add_immutable_routes(
    router: APIRouter, role_check: Callable[..., Awaitable[Session]], prefix: str
) -> None:
    """PUT, PATCH and DELETE on a Thread or a Message: 405 after authorization (11.4, 11.6).

    One route per method, each with its own operation id, so the published
    contract has no duplicate operations.
    """

    async def not_supported(_: Session = Depends(role_check)) -> None:  # noqa: B008
        raise OperationNotSupported()

    for path, what in (
        ("/{thread_id}", "thread"),
        ("/{thread_id}/messages/{message_id}", "message"),
    ):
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
