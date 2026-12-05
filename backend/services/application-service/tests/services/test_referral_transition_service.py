"""Forward, decline and respond against real rows (referral-requests 3, 4, 7, 8; 13.3, 13.4)."""

import asyncio
import itertools
import uuid

import pytest

from app.models.enums import ReferralActorKind, ReferralStatus
from app.services.errors import (
    DependencyUnavailable,
    Forbidden,
    JobNotOpenForReferral,
    JobNotReferralJob,
    NotFound,
    TransitionNotPermitted,
)
from app.services.session import Role, Session
from tests.conftest import Env, requires_db
from tests.fakes import START, admin, candidate, referrer

pytestmark = [pytest.mark.integration, requires_db]

S = ReferralStatus
A = ReferralActorKind
TABLE = {
    (S.REQUESTED, S.SENT_TO_REFERRER, Role.HL_ADMIN),
    (S.REQUESTED, S.DECLINED, Role.HL_ADMIN),
    (S.SENT_TO_REFERRER, S.REFERRED, Role.REFERRER),
    (S.SENT_TO_REFERRER, S.DECLINED, Role.REFERRER),
    (S.SENT_TO_REFERRER, S.DECLINED, Role.HL_ADMIN),
}
# Roles a row permits to reach each target: anything else is forbidden first (3.12).
TARGET_ROLES = {to: {role for _, t, role in TABLE if t is to} for to in S}


async def _forwarded(env: Env, owner: uuid.UUID | None = None) -> tuple[uuid.UUID, uuid.UUID]:
    """A request forwarded through the service; returns (request id, owning referrer)."""
    owner = owner or uuid.uuid4()
    job = env.jobs.add_referral(posted_by=owner)
    request = await env.request_referral(candidate(), job.id)
    await env.referrals(lambda s: s.forward(admin(), request.id))
    return request.id, owner


@pytest.mark.parametrize(("frm", "to", "role"), list(itertools.product(S, S, Role)))
async def test_all_48_combinations(env: Env, frm: S, to: S, role: Role) -> None:
    owner = uuid.uuid4()
    job = env.jobs.add_referral(posted_by=owner)
    request = await env.request_referral(candidate(), job.id)
    # Every row is in the Referrer's scope, so the table alone decides.
    await env.set_referral_status(request.id, frm, owning_referrer=owner)
    account = owner if role is Role.REFERRER else uuid.uuid4()
    session = Session(account_id=account, role=role)
    env.clock.advance(minutes=1)

    call = env.referrals(lambda s: s.transition(session, request.id, to))
    if (frm, to, role) in TABLE:
        row = await call
        assert row.status is to
        assert len(await env.referral_history(request.id)) == 2
        return
    expected = Forbidden if role not in TARGET_ROLES[to] else TransitionNotPermitted
    with pytest.raises(expected) as exc_info:
        await call
    if isinstance(exc_info.value, TransitionNotPermitted):
        assert exc_info.value.current_status == frm.value
    assert (await env.referral_row(request.id)).status is frm
    assert len(await env.referral_history(request.id)) == 1


async def test_forward_stores_the_owning_referrer_and_one_history_entry(env: Env) -> None:
    owner = uuid.uuid4()
    hl = admin()
    job = env.jobs.add_referral(posted_by=owner)
    request = await env.request_referral(candidate(), job.id)
    now = env.clock.advance(hours=2)

    row = await env.referrals(lambda s: s.forward(hl, request.id))

    assert row.status is S.SENT_TO_REFERRER
    assert row.owning_referrer_account_id == owner
    assert row.forwarded_at == now == row.status_changed_at
    entries = await env.referral_history(request.id)
    assert len(entries) == 2
    last = entries[-1]
    assert (last.from_status, last.to_status) == (S.REQUESTED, S.SENT_TO_REFERRER)
    assert last.actor_id == str(hl.account_id) and last.actor_kind is A.HL_ADMIN
    assert last.created_at == now == row.status_changed_at
    assert env.jobs.get_job_calls[-1] == job.id


async def test_referrer_responses_record_the_referrer(env: Env) -> None:
    request_id, owner = await _forwarded(env)
    me = referrer(owner)
    now = env.clock.advance(days=1)

    row = await env.referrals(lambda s: s.respond(me, request_id, S.REFERRED))

    assert row.status is S.REFERRED and row.status_changed_at == now
    last = (await env.referral_history(request_id))[-1]
    assert (last.from_status, last.to_status) == (S.SENT_TO_REFERRER, S.REFERRED)
    assert last.actor_id == str(owner) and last.actor_kind is A.REFERRER
    assert last.created_at == now


async def test_referrer_decline(env: Env) -> None:
    request_id, owner = await _forwarded(env)
    row = await env.referrals(lambda s: s.respond(referrer(owner), request_id, S.DECLINED))
    assert row.status is S.DECLINED
    assert len(await env.referral_history(request_id)) == 3


async def test_hl_decline_after_forwarding_keeps_the_owning_referrer(env: Env) -> None:
    request_id, owner = await _forwarded(env)
    forwarded_at = (await env.referral_row(request_id)).forwarded_at
    env.clock.advance(hours=1)
    calls = len(env.jobs.get_job_calls)

    row = await env.referrals(lambda s: s.decline_admin(admin(), request_id))

    assert row.status is S.DECLINED
    assert row.owning_referrer_account_id == owner and row.forwarded_at == forwarded_at
    # The decision never reads the Job (7.6); the one read is the Candidate's outcome
    # email, after the commit (9.3).
    assert len(env.jobs.get_job_calls) == calls + 1
    # Still the Referrer's Forwarded_Request, read-only now.
    with pytest.raises(TransitionNotPermitted):
        await env.referrals(lambda s: s.respond(referrer(owner), request_id, S.REFERRED))


async def test_hl_decline_from_requested_needs_no_job(env: Env) -> None:
    job = env.jobs.add_referral()
    request = await env.request_referral(candidate(), job.id)
    env.jobs.unavailable = True
    row = await env.referrals(lambda s: s.decline_admin(admin(), request.id))
    assert row.status is S.DECLINED and row.owning_referrer_account_id is None


async def test_referrer_response_succeeds_on_a_closed_job(env: Env) -> None:
    owner = uuid.uuid4()
    request_id, _ = await _forwarded(env, owner)
    job_id = (await env.referral_row(request_id)).job_id
    env.jobs.set_open(job_id, False)
    env.jobs.unavailable = True
    calls = len(env.jobs.get_job_calls)

    row = await env.referrals(lambda s: s.respond(referrer(owner), request_id, S.REFERRED))

    assert row.status is S.REFERRED
    # Only the post-commit outcome email tried the (unavailable) Job contract (8.10, 9.12).
    assert len(env.jobs.get_job_calls) == calls + 1


@pytest.mark.parametrize("failure", ["closed", "not_referral", "unknown", "unavailable"])
async def test_forward_fails_closed(env: Env, failure: str) -> None:
    job = env.jobs.add_referral()
    request = await env.request_referral(candidate(), job.id)
    if failure == "closed":
        env.jobs.set_open(job.id, False)
        error: type[Exception] = JobNotOpenForReferral
    elif failure == "not_referral":
        env.jobs.set_source(job.id, "HL_Posted")
        error = JobNotReferralJob
    elif failure == "unknown":
        del env.jobs.jobs[job.id]
        error = JobNotReferralJob
    else:
        # Covers a malformed contract body too: the client maps a missing or mistyped
        # posted_by to JobUnavailableError (11.8).
        env.jobs.unavailable = True
        error = DependencyUnavailable

    with pytest.raises(error):
        await env.referrals(lambda s: s.forward(admin(), request.id))

    row = await env.referral_row(request.id)
    assert row.status is S.REQUESTED
    assert row.owning_referrer_account_id is None and row.forwarded_at is None
    assert len(await env.referral_history(request.id)) == 1


async def test_forward_on_a_forwarded_request_does_not_read_the_job(env: Env) -> None:
    request_id, _ = await _forwarded(env)
    calls = len(env.jobs.get_job_calls)
    with pytest.raises(TransitionNotPermitted) as exc_info:
        await env.referrals(lambda s: s.forward(admin(), request_id))
    assert exc_info.value.current_status == "Sent_To_Referrer"
    assert len(env.jobs.get_job_calls) == calls


@pytest.mark.parametrize("status", [S.REFERRED, S.DECLINED])
async def test_nothing_leaves_a_terminal_status(env: Env, status: S) -> None:
    request_id, owner = await _forwarded(env)
    await env.referrals(lambda s: s.transition(referrer(owner), request_id, status))
    for session, target in [
        (admin(), S.DECLINED),
        (admin(), S.SENT_TO_REFERRER),
        (referrer(owner), S.REFERRED),
        (referrer(owner), S.DECLINED),
    ]:
        with pytest.raises(TransitionNotPermitted):
            await env.transition(session, request_id, target)
    assert len(await env.referral_history(request_id)) == 3


async def test_referrer_scope_is_not_found_outside_their_forwarded_requests(env: Env) -> None:
    job = env.jobs.add_referral()
    unforwarded = await env.request_referral(candidate(), job.id)
    forwarded, owner = await _forwarded(env)
    other = referrer()

    for request_id, session in [
        (unforwarded.id, referrer(job.posted_by)),
        (forwarded, other),
        (uuid.uuid4(), referrer(owner)),
    ]:
        with pytest.raises(NotFound):
            await env.transition(session, request_id, S.REFERRED)
    assert (await env.referral_row(forwarded)).status is S.SENT_TO_REFERRER


async def test_role_methods_reject_other_roles(env: Env) -> None:
    request_id, owner = await _forwarded(env)
    with pytest.raises(Forbidden):
        await env.referrals(lambda s: s.forward(referrer(owner), request_id))
    with pytest.raises(Forbidden):
        await env.referrals(lambda s: s.decline_admin(candidate(), request_id))
    with pytest.raises(Forbidden):
        await env.referrals(lambda s: s.respond(admin(), request_id, S.REFERRED))
    assert len(await env.referral_history(request_id)) == 2


async def test_unknown_request_is_not_found(env: Env) -> None:
    with pytest.raises(NotFound):
        await env.referrals(lambda s: s.decline_admin(admin(), uuid.uuid4()))


async def test_two_simultaneous_transitions_apply_exactly_one(env: Env) -> None:
    request_id, owner = await _forwarded(env)

    results = await asyncio.gather(
        env.referrals(lambda s: s.respond(referrer(owner), request_id, S.REFERRED)),
        env.referrals(lambda s: s.decline_admin(admin(), request_id)),
        return_exceptions=True,
    )

    applied = [r for r in results if not isinstance(r, BaseException)]
    rejected = [r for r in results if isinstance(r, TransitionNotPermitted)]
    assert len(applied) == 1 and len(rejected) == 1
    row = await env.referral_row(request_id)
    assert rejected[0].current_status == row.status.value
    assert len(await env.referral_history(request_id)) == 3


async def test_two_simultaneous_referrer_responses_apply_one(env: Env) -> None:
    request_id, owner = await _forwarded(env)
    results = await asyncio.gather(
        *(
            env.transition(referrer(owner), request_id, outcome)
            for outcome in (S.REFERRED, S.DECLINED, S.REFERRED)
        ),
        return_exceptions=True,
    )
    assert sum(not isinstance(r, BaseException) for r in results) == 1
    assert sum(isinstance(r, TransitionNotPermitted) for r in results) == 2
    assert len(await env.referral_history(request_id)) == 3


async def test_history_timestamps_come_from_the_clock(env: Env) -> None:
    request_id, owner = await _forwarded(env)
    await env.referrals(lambda s: s.respond(referrer(owner), request_id, S.REFERRED))
    entries = await env.referral_history(request_id)
    assert [e.created_at for e in entries] == [START, START, START]
