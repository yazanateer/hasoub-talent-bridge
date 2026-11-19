"""A Referrer's own Referrer_Threads (threads Requirements 6 to 9, 20).

Router-level role check (Referrer only; a Candidate gets 403, 9.2) plus the
service's standing and row-level rules (9.1). A Referrer never addresses an
Account by id: account Threads are their own (6.3, 9.8). Responses use the
Thread_Referrer_View shapes, with no HL_Admin identity and no Candidate data
(9.6, 9.7).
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
    MessageIn,
    MessageReferrer,
    ThreadCreatedReferrer,
    ThreadPageReferrer,
    ThreadReferrerView,
    ThreadStartIn,
    ThreadSummaryReferrer,
)
from app.services.referrer_threads import ReferrerThreadService, StartResult, ThreadPage
from app.services.session import Role, Session

router = APIRouter()
referrer_only = require_role(Role.REFERRER)

Payload = Annotated[Any, Body()]
PageSize = Annotated[int | None, Query(description="1 to 100, default 50.")]


def _page(page: ThreadPage) -> ThreadPageReferrer:
    return ThreadPageReferrer(
        items=[ThreadSummaryReferrer.model_validate(t) for t in page.threads],
        next_page_token=page.next_page_token,
    )


def _created(result: StartResult) -> ThreadCreatedReferrer:
    return ThreadCreatedReferrer(
        thread=ThreadSummaryReferrer.model_validate(result.thread),
        message=MessageReferrer.model_validate(result.message),
    )


@router.get(
    "/threads",
    response_model=ThreadPageReferrer,
    responses=ERRORS,
    response_model_exclude_none=True,
)
async def list_own_threads(
    page_size: PageSize = None,
    page_token: str | None = None,
    session: Session = Depends(referrer_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadPageReferrer:
    """Every Thread on the Referrer's Account and on the Referral_Jobs they posted (8.2)."""
    return _page(
        await threads.list_own(session=session, page_size=page_size, page_token=page_token)
    )


@router.post(
    "/threads",
    status_code=status.HTTP_201_CREATED,
    response_model=ThreadCreatedReferrer,
    responses=ERRORS,
    openapi_extra=request_body(ThreadStartIn),
)
async def start_account_thread(
    payload: Payload = None,
    session: Session = Depends(referrer_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadCreatedReferrer:
    """A Thread on the Referrer's own Account (6.3)."""
    return _created(
        await threads.start_for_account(session=session, account_id=None, payload=payload)
    )


@router.get(
    "/jobs/{job_id}/threads",
    response_model=ThreadPageReferrer,
    responses=ERRORS,
    response_model_exclude_none=True,
)
async def list_job_threads(
    job_id: uuid.UUID,
    page_size: PageSize = None,
    page_token: str | None = None,
    session: Session = Depends(referrer_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadPageReferrer:
    return _page(
        await threads.list_for_job(
            session=session, job_id=job_id, page_size=page_size, page_token=page_token
        )
    )


@router.post(
    "/jobs/{job_id}/threads",
    status_code=status.HTTP_201_CREATED,
    response_model=ThreadCreatedReferrer,
    responses=ERRORS,
    openapi_extra=request_body(ThreadStartIn),
)
async def start_job_thread(
    job_id: uuid.UUID,
    payload: Payload = None,
    session: Session = Depends(referrer_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadCreatedReferrer:
    return _created(await threads.start_for_job(session=session, job_id=job_id, payload=payload))


@router.get(
    "/threads/{thread_id}",
    response_model=ThreadReferrerView,
    responses=ERRORS,
    response_model_exclude_none=True,
)
async def read_thread(
    thread_id: uuid.UUID,
    cursor: str | None = Query(default=None, description="Return Messages after this one."),
    page_size: PageSize = None,
    session: Session = Depends(referrer_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> ThreadReferrerView:
    page = await threads.read(
        session=session, thread_id=thread_id, cursor=cursor, page_size=page_size
    )
    return ThreadReferrerView(
        thread=ThreadSummaryReferrer.model_validate(page.thread),
        messages=[MessageReferrer.model_validate(m) for m in page.messages],
        cursor=page.cursor,
        next_cursor=page.next_cursor,
    )


@router.post(
    "/threads/{thread_id}/messages",
    status_code=status.HTTP_201_CREATED,
    response_model=MessageReferrer,
    responses=ERRORS,
    openapi_extra=request_body(MessageIn),
)
async def post_message(
    thread_id: uuid.UUID,
    payload: Payload = None,
    session: Session = Depends(referrer_only),  # noqa: B008
    threads: ReferrerThreadService = Depends(get_referrer_thread_service),  # noqa: B008
) -> MessageReferrer:
    message = await threads.post(session=session, thread_id=thread_id, payload=payload)
    return MessageReferrer.model_validate(message)


add_immutable_routes(
    router,
    referrer_only,
    "referrer",
    (("/threads/{thread_id}", "thread"), ("/threads/{thread_id}/messages/{message_id}", "message")),
)
