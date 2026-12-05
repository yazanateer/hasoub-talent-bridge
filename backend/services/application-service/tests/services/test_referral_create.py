"""Creating a Referral_Request (referral-requests Requirements 1, 2; 13.2)."""

import asyncio
import uuid

import pytest

from app.clients.candidate import LifecycleState, NoRecord, Unavailable
from app.models.enums import ReferralActorKind, ReferralStatus
from app.services.errors import (
    DependencyUnavailable,
    Forbidden,
    JobNotOpenForReferral,
    JobNotReferralJob,
    NotFound,
    ReferralNotAvailable,
    ReferralRequestActive,
    ReferralRequestAnswered,
    ValidationFailed,
)
from tests.conftest import Env, requires_db
from tests.fakes import START, admin, candidate, referrer

pytestmark = [pytest.mark.integration, requires_db]

S = ReferralStatus


async def test_approved_candidate_creates_a_requested_request(env: Env) -> None:
    me = candidate()
    job = env.jobs.add_referral()

    request = await env.request_referral(me, job.id)

    assert request.status is S.REQUESTED
    assert request.job_id == job.id
    assert request.candidate_account_id == me.account_id
    assert request.created_at == START == request.status_changed_at
    assert request.owning_referrer_account_id is None and request.forwarded_at is None
    (entry,) = await env.referral_history(request.id)
    assert entry.from_status is None and entry.to_status is S.REQUESTED
    assert entry.actor_id == str(me.account_id)
    assert entry.actor_kind is ReferralActorKind.CANDIDATE
    assert entry.created_at == START


async def test_peers_are_read_on_every_call(env: Env) -> None:
    job = env.jobs.add_referral()
    await env.request_referral(candidate(), job.id)
    await env.request_referral(candidate(), job.id)
    assert env.jobs.get_job_calls == [job.id, job.id]
    assert len(env.candidates.lifecycle_calls) == 2


@pytest.mark.parametrize(
    "state",
    ["Registered", "Under_Review", "One_on_One_Scheduled", "Placed", "Declined"],
)
async def test_candidate_not_approved_active_is_forbidden(env: Env, state: str) -> None:
    env.candidates.lifecycle = LifecycleState(state)
    job = env.jobs.add_referral()
    with pytest.raises(ReferralNotAvailable):
        await env.request_referral(candidate(), job.id)
    assert not await env.referral_rows() and not await env.referral_history()


async def test_candidate_without_a_record_is_forbidden(env: Env) -> None:
    env.candidates.lifecycle = NoRecord()
    with pytest.raises(ReferralNotAvailable):
        await env.request_referral(candidate(), env.jobs.add_referral().id)
    assert not await env.referral_rows()


@pytest.mark.parametrize("session", [admin(), referrer()])
async def test_other_roles_are_forbidden(env: Env, session: object) -> None:
    job = env.jobs.add_referral()
    with pytest.raises(Forbidden):
        await env.referrals(lambda s: s.create(session, "t", job.id, True))  # type: ignore[arg-type]
    assert env.jobs.get_job_calls == [] and not await env.referral_rows()


async def test_unknown_job_is_not_found(env: Env) -> None:
    with pytest.raises(NotFound):
        await env.request_referral(candidate(), uuid.uuid4())
    assert not await env.referral_rows()


async def test_hl_posted_job_does_not_offer_referrals(env: Env) -> None:
    with pytest.raises(JobNotReferralJob):
        await env.request_referral(candidate(), env.jobs.add().id)
    assert not await env.referral_rows()


async def test_closed_referral_job_is_not_open(env: Env) -> None:
    with pytest.raises(JobNotOpenForReferral):
        await env.request_referral(candidate(), env.jobs.add_referral(is_open=False).id)
    assert not await env.referral_rows()


@pytest.mark.parametrize("consent", [False])
async def test_consent_must_be_true(env: Env, consent: bool) -> None:
    job = env.jobs.add_referral()
    with pytest.raises(ValidationFailed) as exc_info:
        await env.referrals(lambda s: s.create(candidate(), "t", job.id, consent))
    assert exc_info.value.fields == ["consent_acknowledgement"]
    assert env.jobs.get_job_calls == [] and env.candidates.lifecycle_calls == []


async def test_eligibility_is_checked_before_the_job(env: Env) -> None:
    env.candidates.lifecycle = LifecycleState("Registered")
    env.jobs.unavailable = True
    with pytest.raises(ReferralNotAvailable):
        await env.request_referral(candidate(), uuid.uuid4())
    assert env.jobs.get_job_calls == []


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (S.REQUESTED, ReferralRequestActive),
        (S.SENT_TO_REFERRER, ReferralRequestActive),
        (S.REFERRED, ReferralRequestAnswered),
        (S.DECLINED, ReferralRequestAnswered),
    ],
)
async def test_duplicate_in_every_status_is_a_conflict(
    env: Env, status: ReferralStatus, error: type[Exception]
) -> None:
    me = candidate()
    job = env.jobs.add_referral()
    first = await env.request_referral(me, job.id)
    await env.set_referral_status(first.id, status)

    with pytest.raises(error) as exc_info:
        await env.request_referral(me, job.id)

    conflict = exc_info.value
    assert conflict.request_id == str(first.id)  # type: ignore[attr-defined]
    assert conflict.current_status == status.value  # type: ignore[attr-defined]
    assert len(await env.referral_rows()) == 1
    assert len(await env.referral_history(first.id)) == 1


@pytest.mark.parametrize(
    ("status", "error"),
    [(S.SENT_TO_REFERRER, ReferralRequestActive), (S.DECLINED, ReferralRequestAnswered)],
)
async def test_duplicate_on_a_now_closed_job_is_the_duplicate_conflict(
    env: Env, status: ReferralStatus, error: type[Exception]
) -> None:
    me = candidate()
    job = env.jobs.add_referral()
    first = await env.request_referral(me, job.id)
    await env.set_referral_status(first.id, status)
    env.jobs.set_open(job.id, False)

    with pytest.raises(error):
        await env.request_referral(me, job.id)


async def test_requests_are_independent_per_job_and_per_candidate(env: Env) -> None:
    me, other = candidate(), candidate()
    jobs = [env.jobs.add_referral() for _ in range(3)]
    for job in jobs:
        await env.request_referral(me, job.id)
    await env.request_referral(other, jobs[0].id)
    assert len(await env.referral_rows()) == 4


async def test_ten_simultaneous_creates_produce_one_request(env: Env) -> None:
    me = candidate()
    job = env.jobs.add_referral()

    results = await asyncio.gather(
        *(env.request_referral(me, job.id) for _ in range(10)), return_exceptions=True
    )

    created = [r for r in results if not isinstance(r, BaseException)]
    conflicts = [r for r in results if isinstance(r, ReferralRequestActive)]
    assert len(created) == 1 and len(conflicts) == 9
    (row,) = await env.referral_rows()
    assert all(c.request_id == str(row.id) for c in conflicts)
    assert all(c.current_status == "Requested" for c in conflicts)
    assert len(await env.referral_history()) == 1


async def test_job_unavailable_writes_nothing_and_allows_a_retry(env: Env) -> None:
    me = candidate()
    job = env.jobs.add_referral()
    env.jobs.unavailable = True
    with pytest.raises(DependencyUnavailable):
        await env.request_referral(me, job.id)
    assert not await env.referral_rows() and not await env.referral_history()

    env.jobs.unavailable = False
    assert (await env.request_referral(me, job.id)).status is S.REQUESTED


async def test_candidate_unavailable_writes_nothing_and_allows_a_retry(env: Env) -> None:
    me = candidate()
    job = env.jobs.add_referral()
    env.candidates.lifecycle = Unavailable()
    with pytest.raises(DependencyUnavailable):
        await env.request_referral(me, job.id)
    assert not await env.referral_rows()
    assert env.jobs.get_job_calls == []

    env.candidates.lifecycle = LifecycleState("Approved_Active")
    assert (await env.request_referral(me, job.id)).status is S.REQUESTED


async def test_store_rejects_a_second_row_for_the_pair(env: Env) -> None:
    """The unique constraint holds even when the service check is bypassed (2.5)."""
    from sqlalchemy.exc import IntegrityError

    from app.models.referral_request import ReferralRequest

    me = candidate()
    job = env.jobs.add_referral()
    first = await env.request_referral(me, job.id)
    await env.set_referral_status(first.id, S.DECLINED)
    async with env.sessionmaker() as db:
        db.add(
            ReferralRequest(
                candidate_account_id=me.account_id,
                job_id=job.id,
                status=S.REQUESTED,
                created_at=START,
                status_changed_at=START,
            )
        )
        with pytest.raises(IntegrityError):
            await db.commit()
