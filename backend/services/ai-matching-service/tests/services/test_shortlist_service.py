"""ShortlistService against a real database (rolled back per test) with fake peers."""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import CandidateServiceUnavailableError
from app.models import (
    Band,
    CandidateSnapshot,
    JobShortlist,
    MatchResult,
    MatchTaskKind,
    OverrideLog,
)
from app.services.errors import BelowThresholdConfirmation, Forbidden, NotFound
from app.services.session import Role, Session
from app.services.shortlist import ShortlistEntry, ShortlistService
from tests.conftest import requires_db
from tests.fakes import FakeCandidateService
from tests.services.test_matching_service import ADMIN, MID_JOB, STRONG_JOB, WEAK_JOB
from tests.services.test_matching_service import Env as MatchEnv
from tests.services.test_snapshot_values import _profile

pytestmark = [pytest.mark.integration, requires_db]

OTHER_ADMIN = Session(account_identifier="acc-admin-2", role=Role.HL_ADMIN)


class Env(MatchEnv):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db)
        self.owner = FakeCandidateService()
        self.shortlist = ShortlistService(
            db, candidate=self.owner, tasks=self.tasks, clock=self._tick
        )

    async def scored(self, job: dict[str, Any], **candidate: Any) -> tuple[str, str, MatchResult]:
        """A candidate, a job and their stored result."""
        record_id = await self.candidate(**candidate)
        job_id = await self.job(**job)
        result = await self.service.compute(record_id=record_id, job_id=job_id)
        assert result is not None
        return record_id, job_id, result

    async def count(self, model: Any, **where: str) -> int:
        query = select(func.count()).select_from(model)
        for column, value in where.items():
            query = query.where(getattr(model, column) == value)
        return int(await self.db.scalar(query) or 0)


@pytest.fixture
def env(db_session: AsyncSession) -> Env:
    return Env(db_session)


# --- Recommended: no confirmation, no override -----------------------------------


async def test_a_recommended_candidate_is_shortlisted_without_any_confirmation(env: Env) -> None:
    record_id, job_id, result = await env.scored(STRONG_JOB)
    assert result.band is Band.RECOMMENDED

    entry = await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=False
    )

    assert entry == ShortlistEntry(
        record_id=record_id, job_id=job_id, created_at=entry.created_at, override=False
    )
    row = await env.db.scalar(select(JobShortlist).where(JobShortlist.record_id == record_id))
    assert row is not None and row.actor_account_identifier == "acc-admin"
    assert await env.count(OverrideLog, record_id=record_id) == 0
    assert env.owner.timeline_attempts == 0 and env.tasks.enqueued == []


# --- below Recommended: the soft confirmation ------------------------------------


@pytest.mark.parametrize(("job", "band"), [(MID_JOB, Band.POSSIBLE_FIT), (WEAK_JOB, Band.STRETCH)])
async def test_below_recommended_asks_first_and_records_nothing(
    env: Env, job: dict[str, Any], band: Band
) -> None:
    """4.4, 4.6: the answer names the score and Band; nothing is written."""
    record_id, job_id, result = await env.scored(job)
    assert result.band is band

    with pytest.raises(BelowThresholdConfirmation) as raised:
        await env.shortlist.recommend(
            session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=False
        )

    assert raised.value.detail == {"score": result.score, "band": band.value}
    assert await env.count(JobShortlist, record_id=record_id) == 0
    assert await env.count(OverrideLog, record_id=record_id) == 0
    assert env.owner.timeline_attempts == 0 and env.tasks.enqueued == []
    # Asking again without confirming changes nothing either.
    with pytest.raises(BelowThresholdConfirmation):
        await env.shortlist.recommend(
            session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=False
        )
    assert await env.count(JobShortlist, record_id=record_id) == 0


async def test_confirming_writes_the_shortlist_the_override_and_the_timeline_event(
    env: Env,
) -> None:
    """4.5"""
    record_id, job_id, result = await env.scored({"title": "Platform Engineer", **MID_JOB})

    entry = await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=True
    )

    assert entry.override is True
    assert await env.count(JobShortlist, record_id=record_id) == 1
    override = await env.db.scalar(select(OverrideLog).where(OverrideLog.record_id == record_id))
    assert override is not None
    assert (
        override.actor_account_identifier,
        override.job_id,
        override.score,
        override.band,
        override.created_at,
    ) == ("acc-admin", job_id, result.score, Band.POSSIBLE_FIT, entry.created_at)
    [event] = env.owner.timeline_events
    assert event.event_type == "match_override_recommended"
    assert (event.record_id, event.actor_id) == (record_id, "acc-admin")
    assert event.idempotency_key == str(override.id)
    assert event.detail == {
        "job_id": job_id,
        "job_title": "Platform Engineer",
        "score": result.score,
        "band": "Possible_Fit",
    }


async def test_recommending_twice_keeps_one_entry_one_override_one_event(env: Env) -> None:
    record_id, job_id, _ = await env.scored(MID_JOB)
    first = await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=True
    )

    # Again, by another admin, with and without the confirmation.
    for confirm in (True, False):
        again = await env.shortlist.recommend(
            session=OTHER_ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=confirm
        )
        assert again == first

    assert await env.count(JobShortlist, record_id=record_id) == 1
    assert await env.count(OverrideLog, record_id=record_id) == 1
    assert len(env.owner.timeline_events) == 1
    row = await env.db.scalar(select(JobShortlist).where(JobShortlist.record_id == record_id))
    assert row is not None and row.actor_account_identifier == "acc-admin"  # the first actor


async def test_the_stored_band_decides_even_when_the_result_is_stale(env: Env) -> None:
    """4.8: a Stale result is still the one the admin sees and acts on."""
    record_id, job_id, _ = await env.scored(MID_JOB)
    await env.service.request_recompute(session=ADMIN, job_id=job_id, record_id=record_id)
    env.tasks.enqueued.clear()

    with pytest.raises(BelowThresholdConfirmation):
        await env.shortlist.recommend(
            session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=False
        )
    entry = await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=True
    )

    assert entry.override is True


# --- the timeline event can fail without undoing the action ----------------------


async def test_an_undelivered_event_keeps_the_override_and_schedules_a_retry(env: Env) -> None:
    record_id, job_id, _ = await env.scored(MID_JOB)
    env.owner.timeline_available = False

    entry = await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=True
    )

    assert entry.override is True
    assert await env.count(JobShortlist, record_id=record_id) == 1
    assert await env.count(OverrideLog, record_id=record_id) == 1
    assert env.owner.timeline_events == []
    assert env.tasks.enqueued == [(MatchTaskKind.TIMELINE_RETRY, record_id, job_id)]

    # The worker's retry: still down, then delivered with the same idempotency key.
    with pytest.raises(CandidateServiceUnavailableError):
        await env.shortlist.redeliver_override(record_id=record_id, job_id=job_id)
    env.owner.timeline_available = True
    assert await env.shortlist.redeliver_override(record_id=record_id, job_id=job_id) is True
    assert await env.shortlist.redeliver_override(record_id=record_id, job_id=job_id) is True
    override = await env.db.scalar(select(OverrideLog).where(OverrideLog.record_id == record_id))
    assert override is not None
    assert [e.idempotency_key for e in env.owner.timeline_events] == [str(override.id)]


async def test_an_event_the_owner_refuses_is_not_retried(env: Env) -> None:
    record_id, job_id, _ = await env.scored(MID_JOB)
    env.owner.timeline_rejected = True

    entry = await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=True
    )

    assert entry.override is True and env.tasks.enqueued == []
    assert await env.count(OverrideLog, record_id=record_id) == 1
    assert await env.shortlist.redeliver_override(record_id=record_id, job_id=job_id) is True


async def test_redelivery_with_no_override_has_nothing_to_send(env: Env) -> None:
    record_id, job_id, _ = await env.scored(STRONG_JOB)
    await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=False
    )

    assert await env.shortlist.redeliver_override(record_id=record_id, job_id=job_id) is True
    assert env.owner.timeline_attempts == 0


# --- the action never decides anything (4.7) -------------------------------------


async def test_recommending_changes_no_candidate_state_and_no_result(env: Env) -> None:
    record_id, job_id, result = await env.scored(WEAK_JOB)
    candidate = await env.db.get(CandidateSnapshot, record_id)
    assert candidate is not None
    before = (candidate.lifecycle_state, candidate.eligible, candidate.synced_at)
    result_before = (result.score, result.band, result.stale, result.computed_at)

    await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=True
    )
    await env.db.refresh(candidate)
    await env.db.refresh(result)

    assert (candidate.lifecycle_state, candidate.eligible, candidate.synced_at) == before
    assert (result.score, result.band, result.stale, result.computed_at) == result_before
    # A Stretch candidate is still ranked and can be recommended like anyone else.
    assert [v.record_id for v in await env.service.ranking(session=ADMIN, job_id=job_id)] == [
        record_id
    ]


async def test_a_pair_without_a_result_or_an_ineligible_candidate_is_not_found(env: Env) -> None:
    record_id, job_id, _ = await env.scored(STRONG_JOB)
    unscored = await env.candidate()
    declined = await env.candidate()
    await env.service.compute(record_id=declined, job_id=job_id)
    env.world.records[declined] = _profile(record_id=declined, lifecycle_state="Declined")
    await env.sync.sync_candidate(declined)

    for missing_record, missing_job in (
        (unscored, job_id),
        (declined, job_id),
        (record_id, "job-unknown"),
        ("rec-unknown", job_id),
    ):
        with pytest.raises(NotFound):
            await env.shortlist.recommend(
                session=ADMIN,
                job_id=missing_job,
                record_id=missing_record,
                confirm_below_threshold=True,
            )
    assert await env.count(JobShortlist, job_id=job_id) == 0


# --- reading the shortlist --------------------------------------------------------


async def test_the_shortlist_lists_a_jobs_entries_oldest_first(env: Env) -> None:
    job_id = await env.job(**MID_JOB)
    other_job = await env.job(**STRONG_JOB)
    strong = await env.candidate(facts={"experience_1": "SQL, Python and Golang services"})
    middle = await env.candidate()
    for record_id in (strong, middle):
        await env.service.compute(record_id=record_id, job_id=job_id)
        await env.service.compute(record_id=record_id, job_id=other_job)
    await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=middle, confirm_below_threshold=True
    )
    await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=strong, confirm_below_threshold=False
    )
    await env.shortlist.recommend(
        session=ADMIN, job_id=other_job, record_id=strong, confirm_below_threshold=False
    )

    entries = await env.shortlist.list_for_job(session=ADMIN, job_id=job_id)

    assert [(e.record_id, e.override) for e in entries] == [(middle, True), (strong, False)]
    assert all(e.job_id == job_id for e in entries)
    assert entries[0].created_at < entries[1].created_at
    assert await env.shortlist.list_for_job(session=ADMIN, job_id=await env.job()) == []
    with pytest.raises(NotFound):
        await env.shortlist.list_for_job(session=ADMIN, job_id="job-unknown")


@pytest.mark.parametrize("role", [Role.CANDIDATE, Role.REFERRER])
async def test_the_shortlist_is_for_admins_only(env: Env, role: Role) -> None:
    record_id, job_id, _ = await env.scored(STRONG_JOB)
    session = Session(account_identifier=f"acc-{uuid.uuid4()}", role=role)

    with pytest.raises(Forbidden):
        await env.shortlist.recommend(
            session=session, job_id=job_id, record_id=record_id, confirm_below_threshold=True
        )
    with pytest.raises(Forbidden):
        await env.shortlist.list_for_job(session=session, job_id=job_id)
    assert await env.count(JobShortlist, job_id=job_id) == 0
