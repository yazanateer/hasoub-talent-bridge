"""CvService against a real database (rolled back per test) with faked peers."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.cv_document import CvDocument
from app.models.cv_version import CvVersion
from app.models.enums import LifecycleState, ParseStatus, TimelineEventType
from app.services.cv import CvService, UploadedFile
from app.services.errors import (
    CvFileTooLarge,
    CvStatusConflict,
    DependencyUnavailable,
    EmptyCvFile,
    Forbidden,
    NotFound,
    ParseTransitionNotPermitted,
    UnsupportedCvFileType,
    ValidationFailed,
)
from app.services.session import Role, Session
from tests.conftest import requires_db
from tests.fakes.cv import PDF_BYTES, FakeAiMatching, FakeObjectStore, docx_bytes

pytestmark = [pytest.mark.integration, requires_db]

NOW = datetime(2026, 10, 25, 12, 0, tzinfo=UTC)


def _settings(**overrides: object) -> Settings:
    return Settings(database_url="postgresql+asyncpg://unused/x", **overrides)  # type: ignore[arg-type]


async def _record(db: AsyncSession, account: str) -> CandidateRecord:
    record = CandidateRecord(
        id=uuid.uuid4(),
        account_identifier=account,
        is_current=True,
        full_name="Dana",
        contact_email="dana@example.com",
        phone_number="+972500000000",
        location="Haifa",
        years_experience=3,
        lifecycle_state=LifecycleState.REGISTERED,
    )
    db.add(record)
    await db.commit()
    return record


class Env:
    def __init__(self, db: AsyncSession, *, available: bool = True, **settings: object) -> None:
        self.db = db
        self.store = FakeObjectStore()
        self.ai = FakeAiMatching(available=available)
        self.now = NOW
        self.service = CvService(db, _settings(**settings), self.store, self.ai, self._tick)

    def _tick(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now


def _candidate(account: str) -> Session:
    return Session(account_identifier=account, role=Role.CANDIDATE)


async def _entries(db: AsyncSession, record_id: uuid.UUID) -> list[CandidateTimelineEntry]:
    result = await db.scalars(
        select(CandidateTimelineEntry)
        .where(CandidateTimelineEntry.record_id == record_id)
        .order_by(CandidateTimelineEntry.seq)
    )
    return list(result.all())


async def _count(db: AsyncSession, model: type[object]) -> int:
    return int(await db.scalar(select(func.count()).select_from(model)) or 0)


async def test_first_upload_creates_document_and_current_version(db_session: AsyncSession) -> None:
    account = f"acct-{uuid.uuid4()}"
    record = await _record(db_session, account)
    env = Env(db_session)

    version = await env.service.upload(
        session=_candidate(account), file=UploadedFile("C:\\docs\\cv.pdf", PDF_BYTES)
    )

    document = await db_session.scalar(select(CvDocument).where(CvDocument.record_id == record.id))
    assert document is not None and document.current_version_id == version.id
    assert version.original_file_name == "cv.pdf"
    assert version.detected_file_type == "application/pdf"
    assert version.file_size_bytes == len(PDF_BYTES)
    assert version.uploaded_at > NOW
    assert env.store.objects[version.storage_ref][0] == PDF_BYTES
    # Accepted parse request moves the version to Parsing.
    assert version.parse_status is ParseStatus.PARSING
    [request] = env.ai.requests
    assert request.cv_version_id == str(version.id) and request.attempt == 1
    assert request.callback_url.startswith(f"/internal/cv-versions/{version.id}/parse-status")
    entries = await _entries(db_session, record.id)
    assert [(e.event_type, e.from_parse_status, e.to_parse_status) for e in entries] == [
        (TimelineEventType.CV_UPLOADED, None, ParseStatus.UPLOADED),
        (TimelineEventType.CV_PARSING, ParseStatus.UPLOADED, ParseStatus.PARSING),
    ]
    assert all(e.actor_id == account and e.from_state is None for e in entries)


async def test_reupload_keeps_prior_version_and_moves_current(db_session: AsyncSession) -> None:
    account = f"acct-{uuid.uuid4()}"
    record = await _record(db_session, account)
    env = Env(db_session)
    first = await env.service.upload(
        session=_candidate(account), file=UploadedFile("a.pdf", PDF_BYTES)
    )
    second = await env.service.upload(
        session=_candidate(account), file=UploadedFile("b.docx", docx_bytes())
    )

    document = await db_session.scalar(select(CvDocument).where(CvDocument.record_id == record.id))
    assert document is not None and document.current_version_id == second.id
    versions = (
        await db_session.scalars(select(CvVersion).where(CvVersion.document_id == document.id))
    ).all()
    assert {v.id for v in versions} == {first.id, second.id}
    assert first.storage_ref in env.store.objects and second.storage_ref in env.store.objects
    reupload = [
        e
        for e in await _entries(db_session, record.id)
        if e.event_type is TimelineEventType.CV_REUPLOADED
    ]
    assert len(reupload) == 1
    assert reupload[0].detail == {
        "version_id": str(second.id),
        "previous_current_version_id": str(first.id),
        "current_version_id": str(second.id),
    }


async def test_parse_unavailable_fails_version_and_keeps_file(db_session: AsyncSession) -> None:
    account = f"acct-{uuid.uuid4()}"
    record = await _record(db_session, account)
    env = Env(db_session, available=False)

    version = await env.service.upload(
        session=_candidate(account), file=UploadedFile("a.pdf", PDF_BYTES)
    )

    assert version.parse_status is ParseStatus.FAILED
    assert env.store.objects[version.storage_ref][0] == PDF_BYTES
    assert version.file_size_bytes == len(PDF_BYTES)
    last = (await _entries(db_session, record.id))[-1]
    assert (last.event_type, last.from_parse_status, last.to_parse_status) == (
        TimelineEventType.CV_PARSE_FAILED,
        ParseStatus.PARSING,
        ParseStatus.FAILED,
    )


@pytest.mark.parametrize(
    ("data", "error"),
    [(b"", EmptyCvFile), (b"plain text", UnsupportedCvFileType), (PDF_BYTES, CvFileTooLarge)],
)
async def test_rejected_upload_changes_nothing(
    db_session: AsyncSession, data: bytes, error: type[Exception]
) -> None:
    account = f"acct-{uuid.uuid4()}"
    await _record(db_session, account)
    env = Env(db_session, max_cv_file_size_bytes="10")
    before = (await _count(db_session, CvVersion), await _count(db_session, CvDocument))

    with pytest.raises(error):
        await env.service.upload(session=_candidate(account), file=UploadedFile("x", data))

    assert (await _count(db_session, CvVersion), await _count(db_session, CvDocument)) == before
    assert env.store.objects == {} and env.ai.requests == []


async def test_non_candidate_and_unregistered_accounts_cannot_upload(
    db_session: AsyncSession,
) -> None:
    env = Env(db_session)
    file = UploadedFile("a.pdf", PDF_BYTES)
    for role in (Role.HL_ADMIN, Role.REFERRER):
        with pytest.raises(Forbidden):
            await env.service.upload(session=Session("someone", role), file=file)
    with pytest.raises(NotFound):
        await env.service.upload(session=_candidate(f"acct-{uuid.uuid4()}"), file=file)
    assert env.store.objects == {}


async def _parsed(env: Env, account: str, name: str = "a.pdf") -> CvVersion:
    """Upload and report Parsed through the internal callback path."""
    version = await env.service.upload(
        session=_candidate(account), file=UploadedFile(name, PDF_BYTES)
    )
    await env.service.apply_reported_status(
        version_id=version.id,
        attempt=version.attempt,
        status=ParseStatus.PARSED,
        token=env.service.callback_token(version.id, version.attempt),
    )
    return version


async def _status(db: AsyncSession, version_id: uuid.UUID) -> tuple[ParseStatus, int]:
    """Re-read a version (a no-op callback rolls back, expiring loaded instances)."""
    version = await db.get(CvVersion, version_id, populate_existing=True)
    assert version is not None
    return version.parse_status, version.attempt


async def _facts_count(db: AsyncSession) -> int:
    return await _count(db, ConfirmedCvFacts)


async def test_reported_status_is_idempotent_and_token_checked(db_session: AsyncSession) -> None:
    account = f"acct-{uuid.uuid4()}"
    record_id = (await _record(db_session, account)).id
    env = Env(db_session)
    version = await _parsed(env, account)
    version_id = version.id
    assert version.parse_status is ParseStatus.PARSED
    token = env.service.callback_token(version_id, 1)

    before = len(await _entries(db_session, record_id))
    await env.service.apply_reported_status(
        version_id=version_id, attempt=1, status=ParseStatus.PARSED, token=token
    )
    assert len(await _entries(db_session, record_id)) == before  # repeated: no-op

    with pytest.raises(Forbidden):
        await env.service.apply_reported_status(
            version_id=version_id, attempt=1, status=ParseStatus.FAILED, token="forged"
        )
    # Parsed -> Failed is not a permitted transition: rejected, nothing changes.
    with pytest.raises(ParseTransitionNotPermitted):
        await env.service.apply_reported_status(
            version_id=version_id, attempt=1, status=ParseStatus.FAILED, token=token
        )
    assert await _status(db_session, version_id) == (ParseStatus.PARSED, 1)
    assert len(await _entries(db_session, record_id)) == before


async def test_review_correct_and_confirm(db_session: AsyncSession) -> None:
    account = f"acct-{uuid.uuid4()}"
    record = await _record(db_session, account)
    env = Env(db_session)
    me = _candidate(account)
    version = await _parsed(env, account)

    view = await env.service.read_extraction(session=me, version_id=version.id)
    assert [(f.name, f.confidence, f.provenance.text) for f in view.fields] == [
        ("email", 0.95, "dana@example.com"),
        ("skills", 0.6, "Python"),
    ]
    await env.service.submit_corrections(
        session=me, version_id=version.id, corrections={"skills": "Python, SQL"}
    )
    with pytest.raises(ValidationFailed):
        await env.service.submit_corrections(
            session=me, version_id=version.id, corrections={"invented": "x"}
        )
    assert await _facts_count(db_session) == 0  # corrections alone never create facts

    confirmed = await env.service.confirm(
        session=me, version_id=version.id, corrections={"email": "dana@corp.example"}
    )
    assert confirmed.parse_status is ParseStatus.CONFIRMED
    facts = await db_session.scalar(
        select(ConfirmedCvFacts).where(ConfirmedCvFacts.version_id == version.id)
    )
    assert facts is not None
    assert facts.facts == {"email": "dana@corp.example", "skills": "Python, SQL"}
    last = (await _entries(db_session, record.id))[-1]
    assert (last.event_type, last.from_parse_status, last.to_parse_status, last.actor_id) == (
        TimelineEventType.CV_CONFIRMED,
        ParseStatus.PARSED,
        ParseStatus.CONFIRMED,
        account,
    )

    # A second confirmation is a conflict naming the current status; nothing changes.
    with pytest.raises(CvStatusConflict) as exc_info:
        await env.service.confirm(session=me, version_id=version.id, corrections={})
    assert exc_info.value.current is ParseStatus.CONFIRMED
    assert await _facts_count(db_session) == 1


async def test_confirm_notifies_matching_after_commit_and_survives_its_failure(
    db_session: AsyncSession,
) -> None:
    """matching-and-scoring C3: confirmation never depends on ai-matching being up."""
    for notify_available in (True, False):
        account = f"acct-{uuid.uuid4()}"
        record = await _record(db_session, account)
        env = Env(db_session)
        env.ai.notify_available = notify_available
        version = await env.service.upload(
            session=_candidate(account), file=UploadedFile("cv.pdf", PDF_BYTES)
        )
        await env.service.apply_reported_status(
            version_id=version.id,
            attempt=1,
            status=ParseStatus.PARSED,
            token=env.service.callback_token(version.id, 1),
        )

        confirmed = await env.service.confirm(
            session=_candidate(account), version_id=version.id, corrections={}
        )

        assert confirmed.parse_status is ParseStatus.CONFIRMED
        facts = await db_session.scalar(
            select(ConfirmedCvFacts).where(ConfirmedCvFacts.version_id == version.id)
        )
        assert facts is not None
        if notify_available:
            [(record_id, facts_version_id, occurred_at)] = env.ai.confirmed
            assert record_id == record.id and facts_version_id == version.id
            assert occurred_at == facts.confirmed_at
        else:
            assert env.ai.confirmed == []


async def test_confirm_requires_parsed_and_ownership(db_session: AsyncSession) -> None:
    owner, other = f"acct-{uuid.uuid4()}", f"acct-{uuid.uuid4()}"
    await _record(db_session, owner)
    await _record(db_session, other)
    env = Env(db_session)
    parsing = await env.service.upload(
        session=_candidate(owner), file=UploadedFile("a.pdf", PDF_BYTES)
    )
    with pytest.raises(CvStatusConflict) as exc_info:
        await env.service.confirm(session=_candidate(owner), version_id=parsing.id, corrections={})
    assert exc_info.value.current is ParseStatus.PARSING

    parsed = await _parsed(env, owner, "b.pdf")
    for action in (
        env.service.confirm(session=_candidate(other), version_id=parsed.id, corrections={}),
        env.service.submit_corrections(
            session=_candidate(other), version_id=parsed.id, corrections={"email": "x"}
        ),
        env.service.read_extraction(session=_candidate(other), version_id=parsed.id),
        env.service.confirm(
            session=Session(owner, Role.HL_ADMIN), version_id=parsed.id, corrections={}
        ),
    ):
        with pytest.raises(Forbidden):
            await action
    assert parsed.parse_status is ParseStatus.PARSED
    assert await _facts_count(db_session) == 0


async def test_extraction_unavailable_is_a_503(db_session: AsyncSession) -> None:
    account = f"acct-{uuid.uuid4()}"
    await _record(db_session, account)
    env = Env(db_session)
    version = await _parsed(env, account)
    env.ai.available = False
    with pytest.raises(DependencyUnavailable):
        await env.service.confirm(
            session=_candidate(account), version_id=version.id, corrections={}
        )
    assert version.parse_status is ParseStatus.PARSED


async def test_retry_from_failed_is_a_new_attempt(db_session: AsyncSession) -> None:
    account = f"acct-{uuid.uuid4()}"
    record_id = (await _record(db_session, account)).id
    env = Env(db_session, available=False)
    version = await env.service.upload(
        session=_candidate(account), file=UploadedFile("a.pdf", PDF_BYTES)
    )
    version_id = version.id
    assert version.parse_status is ParseStatus.FAILED
    view = await env.service.read_document(session=_candidate(account))
    assert view.current_facts is None and view.facts == {}

    env.ai.available = True
    retried = await env.service.retry(session=_candidate(account), version_id=version_id)
    assert (retried.parse_status, retried.attempt) == (ParseStatus.PARSING, 2)
    assert [r.attempt for r in env.ai.requests] == [2]
    # A late callback for the superseded attempt is ignored.
    await env.service.apply_reported_status(
        version_id=version_id,
        attempt=1,
        status=ParseStatus.FAILED,
        token=env.service.callback_token(version_id, 1),
    )
    assert await _status(db_session, version_id) == (ParseStatus.PARSING, 2)
    with pytest.raises(CvStatusConflict):
        await env.service.retry(session=_candidate(account), version_id=version_id)
    events = [e.event_type for e in await _entries(db_session, record_id)]
    assert events.count(TimelineEventType.CV_PARSE_FAILED) == 1


async def test_current_facts_follow_most_recent_confirmed(db_session: AsyncSession) -> None:
    account = f"acct-{uuid.uuid4()}"
    record = await _record(db_session, account)
    env = Env(db_session)
    me = _candidate(account)
    first = await _parsed(env, account, "a.pdf")
    await env.service.confirm(session=me, version_id=first.id, corrections={"skills": "Go"})

    second = await _parsed(env, account, "b.pdf")
    view = await env.service.read_document(session=me)
    assert view.document.current_version_id == second.id
    assert view.current_facts is not None and view.current_facts.version_id == first.id

    await env.service.confirm(session=me, version_id=second.id, corrections={})
    view = await env.service.read_document(session=me)
    assert view.current_facts is not None and view.current_facts.version_id == second.id
    assert set(view.facts) == {first.id, second.id}  # prior facts preserved

    admin_view = await env.service.read_document_admin(
        session=Session("admin", Role.HL_ADMIN), record_id=record.id
    )
    assert [v.id for v in admin_view.versions] == [v.id for v in view.versions]


async def test_row_level_rule_and_file_access(db_session: AsyncSession) -> None:
    owner, other = f"acct-{uuid.uuid4()}", f"acct-{uuid.uuid4()}"
    record = await _record(db_session, owner)
    await _record(db_session, other)
    env = Env(db_session, presigned_url_ttl_seconds=120)
    version = await env.service.upload(
        session=_candidate(owner), file=UploadedFile("a.pdf", PDF_BYTES)
    )

    own = await env.service.file_access(
        session=_candidate(owner), record_id=None, version_id=version.id
    )
    assert own.expires_in_seconds == 120 and own.url.startswith("/cv-files/")
    admin = Session("admin", Role.HL_ADMIN)
    granted = await env.service.file_access(
        session=admin, record_id=record.id, version_id=version.id
    )
    assert granted.record.id == record.id

    with pytest.raises(Forbidden):
        await env.service.file_access(
            session=_candidate(other), record_id=None, version_id=version.id
        )
    with pytest.raises(Forbidden):
        await env.service.file_access(
            session=_candidate(owner), record_id=record.id, version_id=version.id
        )
    with pytest.raises(NotFound):
        await env.service.file_access(session=admin, record_id=uuid.uuid4(), version_id=version.id)
    with pytest.raises(NotFound):
        await env.service.read_document(session=_candidate(other))  # other has no CV
    with pytest.raises(Forbidden):
        await env.service.read_document_admin(session=_candidate(owner), record_id=record.id)
