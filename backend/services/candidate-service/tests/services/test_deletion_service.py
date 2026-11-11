"""DeletionService against a real database (rolled back per test)."""

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.deletion_request import DeletionRequest
from app.models.enums import DeletionStatus, LifecycleState, TimelineEventType
from app.services.deletion import DeletionService
from app.services.errors import DeletionAlreadyOpen, DeletionNotCancellable, Forbidden, NotFound
from app.services.timeline import TimelineService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, REFERRER, candidate, make_record
from tests.fakes.recording import FixedClock

pytestmark = [pytest.mark.integration, requires_db]


def _service(db: AsyncSession) -> DeletionService:
    return DeletionService(db, FixedClock(NOW))


async def _events(db: AsyncSession, rid: uuid.UUID) -> list[CandidateTimelineEntry]:
    rows = await db.scalars(
        select(CandidateTimelineEntry)
        .where(CandidateTimelineEntry.record_id == rid)
        .order_by(CandidateTimelineEntry.seq)
        .execution_options(populate_existing=True)
    )
    return list(rows)


@pytest.mark.parametrize("state", list(LifecycleState))
async def test_request_in_any_state_leaves_the_lifecycle_untouched(
    db_session: AsyncSession, state: LifecycleState
) -> None:
    rid = (await make_record(db_session, account="me", lifecycle_state=state)).id
    request = await _service(db_session).request(session=candidate("me"))
    assert request.status is DeletionStatus.REQUESTED and request.record_id == rid
    record = await db_session.get(CandidateRecord, rid, populate_existing=True)
    assert record is not None and record.lifecycle_state is state
    [entry] = await _events(db_session, rid)
    assert entry.event_type is TimelineEventType.DELETION_REQUESTED
    assert entry.actor_id == "me" and entry.detail is not None
    assert entry.detail["deletion_status"] == "Requested"


async def test_second_open_request_is_a_conflict(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session, account="me")).id
    service = _service(db_session)
    await service.request(session=candidate("me"))
    with pytest.raises(DeletionAlreadyOpen):
        await service.request(session=candidate("me"))
    count = select(func.count()).where(DeletionRequest.record_id == rid)
    assert await db_session.scalar(count) == 1


async def test_cancel_then_request_again(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session, account="me")).id
    service = _service(db_session)
    await service.request(session=candidate("me"))
    cancelled = await service.cancel(session=candidate("me"))
    assert cancelled.status is DeletionStatus.CANCELLED
    with pytest.raises(DeletionNotCancellable) as exc:
        await service.cancel(session=candidate("me"))
    assert exc.value.current is DeletionStatus.CANCELLED
    await service.request(session=candidate("me"))
    events = [e.event_type for e in await _events(db_session, rid)]
    assert events == [
        TimelineEventType.DELETION_REQUESTED,
        TimelineEventType.DELETION_CANCELLED,
        TimelineEventType.DELETION_REQUESTED,
    ]


async def test_cancel_is_refused_once_erasure_started(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session, account="me")).id
    db_session.add(
        DeletionRequest(
            id=uuid.uuid4(),
            record_id=rid,
            status=DeletionStatus.ERASING,
            requested_at=NOW,
            updated_at=NOW,
        )
    )
    await db_session.commit()
    with pytest.raises(DeletionNotCancellable) as exc:
        await _service(db_session).cancel(session=candidate("me"))
    assert exc.value.current is DeletionStatus.ERASING


async def test_only_candidates_with_a_record_may_request(db_session: AsyncSession) -> None:
    service = _service(db_session)
    for session in (ADMIN, REFERRER):
        with pytest.raises(Forbidden):
            await service.request(session=session)
        with pytest.raises(Forbidden):
            await service.cancel(session=session)
    with pytest.raises(NotFound):
        await service.request(session=candidate("nobody"))
    await make_record(db_session, account="me")
    with pytest.raises(NotFound):
        await service.cancel(session=candidate("me"))


async def test_failed_timeline_append_creates_nothing(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    rid = (await make_record(db_session, account="me")).id

    async def broken(*_: object, **__: object) -> None:
        raise RuntimeError("timeline down")

    monkeypatch.setattr(TimelineService, "append", broken)
    with pytest.raises(RuntimeError):
        await _service(db_session).request(session=candidate("me"))
    count = select(func.count()).where(DeletionRequest.record_id == rid)
    assert await db_session.scalar(count) == 0


async def test_admin_list_filters_by_status(db_session: AsyncSession) -> None:
    a = (await make_record(db_session, account="a")).id
    b = (await make_record(db_session, account="b")).id
    service = _service(db_session)
    await service.request(session=candidate("a"))
    await service.request(session=candidate("b"))
    await service.cancel(session=candidate("b"))
    requested = await service.list(session=ADMIN, status=DeletionStatus.REQUESTED)
    cancelled = await service.list(session=ADMIN, status=DeletionStatus.CANCELLED)
    everything = await service.list(session=ADMIN)
    assert a in {r.record_id for r in requested} and b not in {r.record_id for r in requested}
    assert b in {r.record_id for r in cancelled}
    assert {a, b} <= {r.record_id for r in everything}
    with pytest.raises(Forbidden):
        await service.list(session=candidate("a"))
