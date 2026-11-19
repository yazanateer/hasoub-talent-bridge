"""A Candidate's own Candidate_Threads (threads Requirements 1 to 4, 20).

Addressed without a Candidate_Record id: the record is derived from the Session
(1.3). Router-level role check (Candidate only) plus the service's row-level
rule (4.1). Responses use the Thread_Candidate_View shapes, which carry no author
Account_Identifier (4.8). Messages cannot be edited or deleted (11.6).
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
    MessageCandidate,
    MessageIn,
    ThreadCandidateView,
    ThreadCreatedCandidate,
    ThreadPageCandidate,
    ThreadStartIn,
    ThreadSummaryCandidate,
)
from app.services.session import Role, Session
from app.services.threads import ThreadService

router = APIRouter()
candidate_only = require_role(Role.CANDIDATE)

Payload = Annotated[Any, Body()]


@router.get(
    "", response_model=ThreadPageCandidate, responses=ERRORS, response_model_exclude_none=True
)
async def list_own_threads(
    page_size: int | None = Query(default=None, description="1 to 100, default 50."),
    page_token: str | None = Query(default=None),
    session: Session = Depends(candidate_only),  # noqa: B008
    threads: ThreadService = Depends(get_thread_service),  # noqa: B008
) -> ThreadPageCandidate:
    page = await threads.list_threads(
        session=session, record_id=None, page_size=page_size, page_token=page_token
    )
    return ThreadPageCandidate(
        items=[ThreadSummaryCandidate.model_validate(t) for t in page.threads],
        next_page_token=page.next_page_token,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ThreadCreatedCandidate,
    responses=ERRORS,
    openapi_extra=request_body(ThreadStartIn),
)
async def start_own_thread(
    payload: Payload = None,
    session: Session = Depends(candidate_only),  # noqa: B008
    threads: ThreadService = Depends(get_thread_service),  # noqa: B008
) -> ThreadCreatedCandidate:
    result = await threads.start(session=session, record_id=None, payload=payload)
    return ThreadCreatedCandidate(
        thread=ThreadSummaryCandidate.model_validate(result.thread),
        message=MessageCandidate.model_validate(result.message),
    )


@router.get(
    "/{thread_id}",
    response_model=ThreadCandidateView,
    responses=ERRORS,
    response_model_exclude_none=True,
)
async def read_own_thread(
    thread_id: uuid.UUID,
    cursor: str | None = Query(default=None, description="Return Messages after this one."),
    page_size: int | None = Query(default=None, description="1 to 100, default 50."),
    session: Session = Depends(candidate_only),  # noqa: B008
    threads: ThreadService = Depends(get_thread_service),  # noqa: B008
) -> ThreadCandidateView:
    page = await threads.read(
        session=session, record_id=None, thread_id=thread_id, cursor=cursor, page_size=page_size
    )
    return ThreadCandidateView(
        thread=ThreadSummaryCandidate.model_validate(page.thread),
        messages=[MessageCandidate.model_validate(m) for m in page.messages],
        cursor=page.cursor,
        next_cursor=page.next_cursor,
    )


@router.post(
    "/{thread_id}/messages",
    status_code=status.HTTP_201_CREATED,
    response_model=MessageCandidate,
    responses=ERRORS,
    openapi_extra=request_body(MessageIn),
)
async def post_own_message(
    thread_id: uuid.UUID,
    payload: Payload = None,
    session: Session = Depends(candidate_only),  # noqa: B008
    threads: ThreadService = Depends(get_thread_service),  # noqa: B008
) -> MessageCandidate:
    message = await threads.post(
        session=session, record_id=None, thread_id=thread_id, payload=payload
    )
    return MessageCandidate.model_validate(message)


add_immutable_routes(router, candidate_only, "own")
