"""HL_Admin Candidate_Threads by Candidate_Record id (threads Requirements 1 to 4, 20).

Router-level role check (HL_Admin only): a Candidate calling these routes gets 403
even for their own record (4.5); the service re-checks the role (4.1). Responses
use the Thread_Admin_View shapes, with each author Account_Identifier (4.7).
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query, status

from app.api.deps import require_role
from app.api.thread_common import (
    ERRORS,
    add_immutable_routes,
    get_thread_service,
    request_body,
)
from app.schemas.thread import (
    MessageAdmin,
    MessageIn,
    ThreadAdminView,
    ThreadCreatedAdmin,
    ThreadPageAdmin,
    ThreadStartIn,
    ThreadSummaryAdmin,
)
from app.services.session import Role, Session
from app.services.threads import ThreadService

router = APIRouter()
admin_only = require_role(Role.HL_ADMIN)

Payload = Annotated[Any, Body()]


@router.get("", response_model=ThreadPageAdmin, responses=ERRORS, response_model_exclude_none=True)
async def list_record_threads(
    record_id: uuid.UUID,
    page_size: int | None = Query(default=None, description="1 to 100, default 50."),
    page_token: str | None = Query(default=None),
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ThreadService = Depends(get_thread_service),  # noqa: B008
) -> ThreadPageAdmin:
    page = await threads.list_threads(
        session=session, record_id=record_id, page_size=page_size, page_token=page_token
    )
    return ThreadPageAdmin(
        items=[ThreadSummaryAdmin.model_validate(t) for t in page.threads],
        next_page_token=page.next_page_token,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ThreadCreatedAdmin,
    responses=ERRORS,
    openapi_extra=request_body(ThreadStartIn),
)
async def start_record_thread(
    record_id: uuid.UUID,
    payload: Payload = None,
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ThreadService = Depends(get_thread_service),  # noqa: B008
) -> ThreadCreatedAdmin:
    result = await threads.start(session=session, record_id=record_id, payload=payload)
    return ThreadCreatedAdmin(
        thread=ThreadSummaryAdmin.model_validate(result.thread),
        message=MessageAdmin.model_validate(result.message),
    )


@router.get(
    "/{thread_id}",
    response_model=ThreadAdminView,
    responses=ERRORS,
    response_model_exclude_none=True,
)
async def read_record_thread(
    record_id: uuid.UUID,
    thread_id: uuid.UUID,
    cursor: str | None = Query(default=None, description="Return Messages after this one."),
    page_size: int | None = Query(default=None, description="1 to 100, default 50."),
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ThreadService = Depends(get_thread_service),  # noqa: B008
) -> ThreadAdminView:
    page = await threads.read(
        session=session,
        record_id=record_id,
        thread_id=thread_id,
        cursor=cursor,
        page_size=page_size,
    )
    return ThreadAdminView(
        thread=ThreadSummaryAdmin.model_validate(page.thread),
        messages=[MessageAdmin.model_validate(m) for m in page.messages],
        cursor=page.cursor,
        next_cursor=page.next_cursor,
    )


@router.post(
    "/{thread_id}/messages",
    status_code=status.HTTP_201_CREATED,
    response_model=MessageAdmin,
    responses=ERRORS,
    openapi_extra=request_body(MessageIn),
)
async def post_record_message(
    record_id: uuid.UUID,
    thread_id: uuid.UUID,
    payload: Payload = None,
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ThreadService = Depends(get_thread_service),  # noqa: B008
) -> MessageAdmin:
    message = await threads.post(
        session=session, record_id=record_id, thread_id=thread_id, payload=payload
    )
    return MessageAdmin.model_validate(message)


add_immutable_routes(router, admin_only, "record")
