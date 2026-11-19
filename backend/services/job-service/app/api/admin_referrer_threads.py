"""HL_Admin Referrer_Threads (threads Requirements 6 to 9, 13, 20).

Router-level role check (HL_Admin only) plus the service's re-check. HL starts
and lists Threads on a Referrer Account or a Referral_Job, reads and posts in any
Thread, and alone reads the Thread_Event log (13.5, 13.6). Responses use the
Thread_Admin_View shapes, with each author's Account_Identifier (9.5).
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query, status

from app.api.deps import require_role
from app.api.thread_common import (
    ERRORS,
    add_immutable_routes,
    get_referrer_thread_service,
    request_body,
)
from app.schemas.referrer_thread import (
    MessageAdmin,
    MessageIn,
    ThreadAdminView,
    ThreadCreatedAdmin,
    ThreadEventOut,
    ThreadEventPage,
    ThreadPageAdmin,
    ThreadStartIn,
    ThreadSummaryAdmin,
)
from app.services.referrer_threads import ReferrerThreadService, StartResult, ThreadPage
from app.services.session import Role, Session

router = APIRouter()
admin_only = require_role(Role.HL_ADMIN)

Payload = Annotated[Any, Body()]
PageSize = Annotated[int | None, Query(description="1 to 100, default 50.")]


def _page(page: ThreadPage) -> ThreadPageAdmin:
    return ThreadPageAdmin(
        items=[ThreadSummaryAdmin.model_validate(t) for t in page.threads],
        next_page_token=page.next_page_token,
    )


def _created(result: StartResult) -> ThreadCreatedAdmin:
    return ThreadCreatedAdmin(
        thread=ThreadSummaryAdmin.model_validate(result.thread),
        message=MessageAdmin.model_validate(result.message),
    )


@router.get(
    "/referrers/{account_id}/threads",
    response_model=ThreadPageAdmin,
    responses=ERRORS,
    response_model_exclude_none=True,
)
async def list_account_threads(
    account_id: uuid.UUID,
    page_size: PageSize = None,
    page_token: str | None = None,
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadPageAdmin:
    return _page(
        await threads.list_for_account(
            session=session, account_id=account_id, page_size=page_size, page_token=page_token
        )
    )


@router.post(
    "/referrers/{account_id}/threads",
    status_code=status.HTTP_201_CREATED,
    response_model=ThreadCreatedAdmin,
    responses=ERRORS,
    openapi_extra=request_body(ThreadStartIn),
)
async def start_account_thread(
    account_id: uuid.UUID,
    payload: Payload = None,
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadCreatedAdmin:
    return _created(
        await threads.start_for_account(session=session, account_id=account_id, payload=payload)
    )


@router.get(
    "/jobs/{job_id}/threads",
    response_model=ThreadPageAdmin,
    responses=ERRORS,
    response_model_exclude_none=True,
)
async def list_job_threads(
    job_id: uuid.UUID,
    page_size: PageSize = None,
    page_token: str | None = None,
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadPageAdmin:
    return _page(
        await threads.list_for_job(
            session=session, job_id=job_id, page_size=page_size, page_token=page_token
        )
    )


@router.post(
    "/jobs/{job_id}/threads",
    status_code=status.HTTP_201_CREATED,
    response_model=ThreadCreatedAdmin,
    responses=ERRORS,
    openapi_extra=request_body(ThreadStartIn),
)
async def start_job_thread(
    job_id: uuid.UUID,
    payload: Payload = None,
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadCreatedAdmin:
    return _created(await threads.start_for_job(session=session, job_id=job_id, payload=payload))


@router.get(
    "/referrer-threads/{thread_id}",
    response_model=ThreadAdminView,
    responses=ERRORS,
    response_model_exclude_none=True,
)
async def read_thread(
    thread_id: uuid.UUID,
    cursor: str | None = Query(default=None, description="Return Messages after this one."),
    page_size: PageSize = None,
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadAdminView:
    page = await threads.read(
        session=session, thread_id=thread_id, cursor=cursor, page_size=page_size
    )
    return ThreadAdminView(
        thread=ThreadSummaryAdmin.model_validate(page.thread),
        messages=[MessageAdmin.model_validate(m) for m in page.messages],
        cursor=page.cursor,
        next_cursor=page.next_cursor,
    )


@router.post(
    "/referrer-threads/{thread_id}/messages",
    status_code=status.HTTP_201_CREATED,
    response_model=MessageAdmin,
    responses=ERRORS,
    openapi_extra=request_body(MessageIn),
)
async def post_message(
    thread_id: uuid.UUID,
    payload: Payload = None,
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> MessageAdmin:
    message = await threads.post(session=session, thread_id=thread_id, payload=payload)
    return MessageAdmin.model_validate(message)


@router.get(
    "/referrer-threads/{thread_id}/events",
    response_model=ThreadEventPage,
    responses=ERRORS,
    response_model_exclude_none=True,
)
async def list_events(
    thread_id: uuid.UUID,
    page_size: PageSize = None,
    page_token: str | None = None,
    session: Session = Depends(admin_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadEventPage:
    page = await threads.events(
        session=session, thread_id=thread_id, page_size=page_size, page_token=page_token
    )
    return ThreadEventPage(
        items=[ThreadEventOut.model_validate(e) for e in page.events],
        next_page_token=page.next_page_token,
    )


add_immutable_routes(
    router,
    admin_only,
    "admin",
    (
        ("/referrer-threads/{thread_id}", "thread"),
        ("/referrer-threads/{thread_id}/messages/{message_id}", "message"),
        ("/referrer-threads/{thread_id}/events/{event_id}", "event"),
    ),
)
