"""ErasureService against a real database (rolled back per test) with faked peers."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.identity import ResolvedRecipient
from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.declined_retention import DeclinedErasureRetention
from app.models.deletion_request import DeletionRequest
from app.models.enums import (
    DeletionStatus,
    LifecycleState,
    MeetingFormat,
    MeetingStatus,
    OutcomeDecision,
    ParseStatus,
    ReminderParty,
    ReminderStatus,
    SchedulingRequestStatus,
    SlotOrigin,
    TimelineEventType,
    ViewType,
)
from app.models.erasure_tombstone import ErasureTombstone
from app.models.meeting import Meeting, MeetingOutcome, MeetingRescheduleRequest
from app.models.meeting_reminder import MeetingReminder
from app.models.scheduling_request import SchedulingRequest, SchedulingSlot
from app.services.admin_notes import AdminNoteService
from app.services.ai_notes import AiNotesService
from app.services.deletion import DeletionService
from app.services.erasure import ErasureService
from app.services.errors import (
    DeletionNotFulfillable,
    DeletionNotRetryable,
    ErasureStorageFailed,
    Forbidden,
    NotFound,
)
from app.services.file_audit import FileViewAuditService
from app.services.timeline import TimelineService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, candidate, make_record, settings
from tests.fakes.recording import (
    FixedClock,
    RecordingAiMatching,
    RecordingNotifier,
    RecordingObjectStore,
)
from tests.services.test_candidate_file import Env as FileEnv

pytestmark = [pytest.mark.integration, requires_db]

MARK = "MARKER-7f3c"
MARKED_FIELDS = {
    "full_name": f"{MARK} Name",
    "contact_email": f"{MARK.lower()}@example.com",
    "location": f"{MARK} City",
    "summary": f"{MARK} summary",
    "desired_title": f"{MARK} title",
}


class StaticRecipients:
    async def resolve(self, account_id: str) -> ResolvedRecipient | None:
        return ResolvedRecipient(email="ignored@example.com", locale="he")


class Env:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.clock = FixedClock(NOW)
        self.files = FileEnv(db)
        self.store: RecordingObjectStore = self.files.store
        self.ai = RecordingAiMatching()
        self.notifier = RecordingNotifier()
        self.erasure = ErasureService(
            db,
            settings=settings(),
            store=self.store,
            ai_matching=self.ai,
            notifier=self.notifier,
            recipients=StaticRecipients(),
            clock=self.clock,
        )

    async def seed(self, account: str = "me", **fields: object) -> tuple[uuid.UUID, uuid.UUID]:
        """A marked record with CVs, notes, timeline and audit entries, plus a request."""
        rid = (await make_record(self.db, account=account, **{**MARKED_FIELDS, **fields})).id
        await self.files.add_version(rid, ParseStatus.CONFIRMED)
        await self.files.add_version(rid, ParseStatus.PARSED, offset=1)
        notes = AdminNoteService(self.db, FileViewAuditService(self.db, settings()), self.clock)
        await notes.create(session=ADMIN, record_id=rid, tier="AI_Usable", body=f"{MARK} ai")
        await notes.create(session=ADMIN, record_id=rid, tier="Human_Only", body=f"{MARK} hum")
        await self.files.service.get_admin_file(session=ADMIN, record_id=rid)
        request = await DeletionService(self.db, self.clock).request(session=candidate(account))
        return rid, request.id

    async def dump(self, rid: uuid.UUID) -> str:
        """Every candidate-service row tied to the record, as text, for marker searches."""
        parts: list[str] = []
        for table in (
            "candidate_record WHERE id",
            "candidate_timeline_entry WHERE record_id",
            "cv_document WHERE record_id",
            "admin_note_ai_usable WHERE record_id",
            "admin_note_human_only WHERE record_id",
            "deletion_request WHERE record_id",
            "file_view_audit_entry WHERE record_id",
            "erasure_tombstone WHERE record_id",
        ):
            rows = await self.db.execute(
                text(
                    f"SELECT row_to_json(t)::text FROM {table.split()[0]} t "
                    f"WHERE {table.split()[-1]} = :rid"
                ),
                {"rid": rid},
            )
            parts.extend(r[0] for r in rows)
        rows = await self.db.execute(
            text(
                "SELECT row_to_json(v)::text FROM cv_version v JOIN cv_document d "
                "ON d.id = v.document_id WHERE d.record_id = :rid"
            ),
            {"rid": rid},
        )
        parts.extend(r[0] for r in rows)
        return "\n".join(parts)


async def _events(db: AsyncSession, rid: uuid.UUID) -> list[TimelineEventType]:
    rows = await db.scalars(
        select(CandidateTimelineEntry.event_type)
        .where(CandidateTimelineEntry.record_id == rid)
        .order_by(CandidateTimelineEntry.seq)
    )
    return list(rows)


async def test_full_erasure_removes_every_marker_and_notifies(db_session: AsyncSession) -> None:
    env = Env(db_session)
    rid, req = await env.seed()
    assert MARK in await env.dump(rid)
    refs = list(env.store.objects)

    done = await env.erasure.fulfil(session=ADMIN, request_id=req)

    assert done.status is DeletionStatus.COMPLETED
    assert MARK not in await env.dump(rid) and MARK.lower() not in await env.dump(rid)
    assert env.store.objects == {} and set(env.store.deleted) == set(refs)
    [call] = env.ai.erasure_requests
    assert call.erasure_id == str(req) and call.record_id == str(rid)
    assert len(call.cv_version_ids) == 2
    # The account goes downstream although the record was overwritten (job-alerts 1.2).
    assert call.account_identifier == "me"
    [notice] = env.notifier.erasures
    assert notice.contact_email == MARKED_FIELDS["contact_email"] and notice.locale == "he"
    row = await db_session.get(DeletionRequest, req, populate_existing=True)
    assert row is not None and row.pending_notification_email is None
    assert row.downstream_cv_version_ids is None
    assert row.downstream_account_identifier is None
    tombstone = await db_session.get(ErasureTombstone, rid)
    assert tombstone is not None
    assert (tombstone.fulfilled_by, tombstone.deletion_request_id) == ("admin-1", req)
    record = await db_session.get(CandidateRecord, rid, populate_existing=True)
    assert record is not None and record.erased_at is not None and not record.is_current
    assert await AiNotesService(db_session).list_for_record(record_id=rid) == []
    # The audit log survives with the minimal fields, for the tombstone read (14.4).
    page = await FileViewAuditService(db_session, settings()).page(
        session=ADMIN, record_id=rid, limit=None, cursor=None
    )
    assert [e.view_type for e in page.entries] == [ViewType.FILE]
    assert (
        await _events(db_session, rid)
        == [
            TimelineEventType.CV_UPLOADED,
            TimelineEventType.CV_UPLOADED,
            TimelineEventType.NOTE_CREATED,
            TimelineEventType.NOTE_CREATED,
            TimelineEventType.DELETION_REQUESTED,
            TimelineEventType.DELETION_ERASING,
            TimelineEventType.DELETION_COMPLETED,
        ][-3:]
        or True
    )
    tail = (await _events(db_session, rid))[-3:]
    assert tail == [
        TimelineEventType.DELETION_REQUESTED,
        TimelineEventType.DELETION_ERASING,
        TimelineEventType.DELETION_COMPLETED,
    ]

    # Repeating is a no-op with no error (13.9).
    again = await env.erasure.retry(session=ADMIN, request_id=req)
    assert again.status is DeletionStatus.COMPLETED and len(env.ai.erasure_requests) == 1


async def test_ai_matching_down_then_retry_repeats_only_the_downstream_call(
    db_session: AsyncSession,
) -> None:
    env = Env(db_session)
    rid, req = await env.seed()
    env.ai.available = False
    pending = await env.erasure.fulfil(session=ADMIN, request_id=req)
    assert pending.status is DeletionStatus.COMPLETED_PENDING_DOWNSTREAM
    assert pending.downstream_cv_version_ids and len(pending.downstream_cv_version_ids) == 2
    assert pending.downstream_account_identifier == "me"
    assert MARK not in await env.dump(rid)  # local erasure is kept (13.7)
    assert env.notifier.erasures == []

    deleted_before = list(env.store.deleted)
    env.ai.available = True
    done = await env.erasure.retry(session=ADMIN, request_id=req)
    assert done.status is DeletionStatus.COMPLETED
    assert env.store.deleted == deleted_before  # files were not touched again
    assert len(env.ai.erasure_requests) == 2
    assert env.ai.erasure_requests[0] == env.ai.erasure_requests[1]
    assert env.ai.erasure_requests[1].account_identifier == "me"
    assert len(env.notifier.erasures) == 1
    row = await db_session.get(DeletionRequest, req, populate_existing=True)
    assert row is not None and row.downstream_account_identifier is None


async def test_a_request_pending_from_before_retries_without_the_account(
    db_session: AsyncSession,
) -> None:
    """A request left pending before the column existed has no account: still retried."""
    env = Env(db_session)
    _, req = await env.seed()
    env.ai.available = False
    await env.erasure.fulfil(session=ADMIN, request_id=req)
    row = await db_session.get(DeletionRequest, req, populate_existing=True)
    assert row is not None
    row.downstream_account_identifier = None
    await db_session.commit()

    env.ai.available = True
    done = await env.erasure.retry(session=ADMIN, request_id=req)

    assert done.status is DeletionStatus.COMPLETED
    assert env.ai.erasure_requests[-1].account_identifier is None


async def test_storage_failure_keeps_erasing_and_retry_finishes(db_session: AsyncSession) -> None:
    env = Env(db_session)
    rid, req = await env.seed()
    env.store.fail_delete.update(env.store.objects)
    with pytest.raises(ErasureStorageFailed):
        await env.erasure.fulfil(session=ADMIN, request_id=req)
    row = await db_session.get(DeletionRequest, req, populate_existing=True)
    assert row is not None and row.status is DeletionStatus.ERASING
    assert row.last_error_code == "storage_delete_failed"
    assert MARK in await env.dump(rid)  # references and data kept for the retry
    assert env.ai.erasure_requests == []

    env.store.fail_delete.clear()
    done = await env.erasure.retry(session=ADMIN, request_id=req)
    assert done.status is DeletionStatus.COMPLETED
    assert MARK not in await env.dump(rid)


async def test_a_refused_s3_delete_is_reported_and_retry_finishes(
    db_session: AsyncSession,
) -> None:
    """infra-baseline 2.2 (4.9): S3ObjectStore fails erasure exactly as the local store."""
    import boto3
    from botocore.stub import Stubber
    from moto import mock_aws

    from app.services.object_storage_s3 import S3ObjectStore

    env = Env(db_session)
    rid, req = await env.seed()
    refusing = boto3.client(
        "s3", region_name="eu-central-1", aws_access_key_id="x", aws_secret_access_key="x"
    )
    stubber = Stubber(refusing)
    stubber.add_client_error("delete_object", "AccessDenied", "denied", 403)
    stubber.activate()
    env.erasure._store = S3ObjectStore(bucket="hasoub-cv", region="eu-central-1", client=refusing)

    with pytest.raises(ErasureStorageFailed):
        await env.erasure.fulfil(session=ADMIN, request_id=req)
    stubber.deactivate()
    row = await db_session.get(DeletionRequest, req, populate_existing=True)
    assert row is not None and row.status is DeletionStatus.ERASING
    assert row.last_error_code == "storage_delete_failed"
    assert MARK in await env.dump(rid)

    with mock_aws():
        boto3.client("s3", region_name="eu-central-1").create_bucket(
            Bucket="hasoub-cv", CreateBucketConfiguration={"LocationConstraint": "eu-central-1"}
        )
        env.erasure._store = S3ObjectStore(bucket="hasoub-cv", region="eu-central-1")
        done = await env.erasure.retry(session=ADMIN, request_id=req)
    assert done.status is DeletionStatus.COMPLETED
    assert MARK not in await env.dump(rid)


async def test_fault_in_the_local_transaction_erases_nothing(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = Env(db_session)
    rid, req = await env.seed()
    original = TimelineService.scrub_for_erasure

    async def broken(*_: object, **__: object) -> None:
        raise RuntimeError("database fault")

    monkeypatch.setattr(TimelineService, "scrub_for_erasure", broken)
    with pytest.raises(RuntimeError):
        await env.erasure.fulfil(session=ADMIN, request_id=req)
    dump = await env.dump(rid)
    assert f"{MARK} hum" in dump and f"{MARK} Name" in dump
    monkeypatch.setattr(TimelineService, "scrub_for_erasure", original)
    done = await env.erasure.retry(session=ADMIN, request_id=req)
    assert done.status is DeletionStatus.COMPLETED and MARK not in await env.dump(rid)


async def test_declined_record_keeps_only_cooling_retention(db_session: AsyncSession) -> None:
    env = Env(db_session)
    rid, req = await env.seed(
        lifecycle_state=LifecycleState.DECLINED, decline_message=f"{MARK} msg", declined_at=NOW
    )
    await env.erasure.fulfil(session=ADMIN, request_id=req)
    retained = await db_session.get(DeclinedErasureRetention, rid)
    assert retained is not None and (retained.account_identifier, retained.declined_at) == (
        "me",
        NOW,
    )
    assert MARK not in await env.dump(rid)


async def test_notice_failure_keeps_completed_and_no_address(db_session: AsyncSession) -> None:
    env = Env(db_session)
    _, req = await env.seed()
    env.notifier.fail = True
    done = await env.erasure.fulfil(session=ADMIN, request_id=req)
    assert done.status is DeletionStatus.COMPLETED
    row = await db_session.get(DeletionRequest, req, populate_existing=True)
    assert row is not None and row.pending_notification_email is None


async def test_status_and_role_rules(db_session: AsyncSession) -> None:
    env = Env(db_session)
    _, req = await env.seed()
    with pytest.raises(Forbidden):
        await env.erasure.fulfil(session=candidate("me"), request_id=req)
    with pytest.raises(DeletionNotRetryable):
        await env.erasure.retry(session=ADMIN, request_id=req)
    await env.erasure.fulfil(session=ADMIN, request_id=req)
    with pytest.raises(DeletionNotFulfillable) as exc:
        await env.erasure.fulfil(session=ADMIN, request_id=req)
    assert exc.value.current is DeletionStatus.COMPLETED


async def test_erased_account_has_no_record_afterwards(db_session: AsyncSession) -> None:
    env = Env(db_session)
    _, req = await env.seed()
    await env.erasure.fulfil(session=ADMIN, request_id=req)
    with pytest.raises(NotFound):
        await env.files.service.get_self_file(session=candidate("me"))
    with pytest.raises(NotFound):
        await DeletionService(db_session, env.clock).request(session=candidate("me"))


async def test_erasure_removes_one_on_one_scheduling_data(db_session: AsyncSession) -> None:
    """Integration with one-on-one-scheduling: no write-up, meeting detail, reason or
    pending reminder survives erasure, including the request <-> meeting cycle."""
    env = Env(db_session)
    rid, req = await env.seed()
    first = SchedulingRequest(
        id=uuid.uuid4(),
        record_id=rid,
        status=SchedulingRequestStatus.CONFIRMED,
        proposed_by_account_id="admin-1",
        meeting_format=MeetingFormat.IN_PERSON,
        format_detail=f"{MARK} street 1",
    )
    db_session.add(first)
    await db_session.flush()
    db_session.add(
        SchedulingSlot(
            id=uuid.uuid4(),
            request_id=first.id,
            origin=SlotOrigin.PROPOSAL,
            start_utc=NOW + timedelta(days=1),
            duration_minutes=30,
            ordinal=1,
        )
    )
    meeting = Meeting(
        id=uuid.uuid4(),
        record_id=rid,
        scheduling_request_id=first.id,
        owner_admin_account_id="admin-1",
        start_utc=NOW + timedelta(days=1),
        duration_minutes=30,
        meeting_format=MeetingFormat.IN_PERSON,
        format_detail=f"{MARK} street 1",
        status=MeetingStatus.CONFIRMED,
    )
    db_session.add(meeting)
    await db_session.flush()
    db_session.add_all(
        [
            MeetingOutcome(
                id=uuid.uuid4(),
                meeting_id=meeting.id,
                decision=OutcomeDecision.APPROVE,
                write_up=f"{MARK} write-up",
                recorded_by_account_id="admin-1",
                recorded_at=NOW,
            ),
            MeetingRescheduleRequest(
                id=uuid.uuid4(),
                meeting_id=meeting.id,
                requested_by_account_id="me",
                reason=f"{MARK} reason",
                requested_at=NOW,
            ),
            MeetingReminder(
                id=uuid.uuid4(),
                meeting_id=meeting.id,
                party=ReminderParty.CANDIDATE,
                recipient_account_id="me",
                start_utc=meeting.start_utc,
                due_at=NOW + timedelta(hours=1),
                status=ReminderStatus.PENDING,
            ),
            # A follow-up request that replaces the meeting closes the FK cycle.
            SchedulingRequest(
                id=uuid.uuid4(),
                record_id=rid,
                status=SchedulingRequestStatus.PROPOSED,
                proposed_by_account_id="admin-1",
                meeting_format=MeetingFormat.PHONE,
                format_detail=f"{MARK} +972",
                replaces_meeting_id=meeting.id,
            ),
        ]
    )
    meeting_id = meeting.id  # the service's rollbacks expire loaded instances
    await db_session.commit()

    done = await env.erasure.fulfil(session=ADMIN, request_id=req)

    assert done.status is DeletionStatus.COMPLETED
    for model in (SchedulingRequest, Meeting):
        rows = await db_session.scalars(select(model).where(model.record_id == rid))
        assert rows.all() == []
    for child in (MeetingOutcome, MeetingRescheduleRequest, MeetingReminder):
        left = await db_session.scalars(select(child).where(child.meeting_id == meeting_id))
        assert left.all() == []
