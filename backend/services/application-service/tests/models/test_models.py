"""Store-level guarantees: one application per pair, append-only timeline,
immutable candidate and job (2.1, 2.3, 2.6, 6.2)."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.application import Application, ApplicationColumnImmutable
from app.models.application_timeline import ApplicationTimelineEntry, TimelineEntryImmutable
from app.models.enums import ActorKind, ApplicationStatus
from tests.conftest import requires_db
from tests.fakes import START

pytestmark = [pytest.mark.integration, requires_db]

_INSERT = (
    "INSERT INTO application (id, candidate_account_id, job_id, status, created_at,"
    " status_changed_at) VALUES (:id, :c, :j, '{status}', now(), now())"
)


def _application(candidate: uuid.UUID, job: uuid.UUID) -> Application:
    return Application(
        id=uuid.uuid4(),
        candidate_account_id=candidate,
        job_id=job,
        status=ApplicationStatus.INTERESTED,
        created_at=START,
        status_changed_at=START,
    )


async def test_duplicate_pair_rejected_by_the_database(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    candidate, job = uuid.uuid4(), uuid.uuid4()
    async with sessionmaker() as db:
        db.add(_application(candidate, job))
        await db.commit()
    async with sessionmaker() as db:
        db.add(_application(candidate, job))
        with pytest.raises(IntegrityError, match="uq_application_candidate_job"):
            await db.commit()
    # Raw SQL cannot get around it either.
    async with sessionmaker() as db:
        with pytest.raises(IntegrityError, match="uq_application_candidate_job"):
            await db.execute(
                text(_INSERT.format(status="Interested")),
                {"id": uuid.uuid4(), "c": candidate, "j": job},
            )


async def test_same_candidate_other_job_and_other_candidate_same_job_are_allowed(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    candidate, job = uuid.uuid4(), uuid.uuid4()
    async with sessionmaker() as db:
        db.add_all(
            [
                _application(candidate, job),
                _application(candidate, uuid.uuid4()),
                _application(uuid.uuid4(), job),
            ]
        )
        await db.commit()


async def test_unknown_status_rejected_by_the_database(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with sessionmaker() as db:
        with pytest.raises(IntegrityError, match="ck_application_status"):
            await db.execute(
                text(_INSERT.format(status="Ghosted")),
                {"id": uuid.uuid4(), "c": uuid.uuid4(), "j": uuid.uuid4()},
            )


async def test_candidate_and_job_are_immutable(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    app = _application(uuid.uuid4(), uuid.uuid4())
    async with sessionmaker() as db:
        db.add(app)
        await db.commit()
        loaded = await db.get(Application, app.id)
        assert loaded is not None
        with pytest.raises(ApplicationColumnImmutable):
            loaded.candidate_account_id = uuid.uuid4()
        with pytest.raises(ApplicationColumnImmutable):
            loaded.job_id = uuid.uuid4()
        # Re-assigning the same value is not a change.
        loaded.job_id = app.job_id


async def test_timeline_entries_cannot_be_updated_or_deleted(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    app = _application(uuid.uuid4(), uuid.uuid4())
    async with sessionmaker() as db:
        db.add(app)
        await db.flush()
        entry = ApplicationTimelineEntry(
            application_id=app.id,
            from_status=None,
            to_status=ApplicationStatus.INTERESTED,
            actor_id=str(app.candidate_account_id),
            actor_kind=ActorKind.CANDIDATE,
            created_at=START,
        )
        db.add(entry)
        await db.commit()

        entry.to_status = ApplicationStatus.HIRED
        with pytest.raises(TimelineEntryImmutable):
            await db.commit()
        await db.rollback()

        await db.delete(entry)
        with pytest.raises(TimelineEntryImmutable):
            await db.commit()
        await db.rollback()
