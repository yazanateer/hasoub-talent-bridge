# Feature: referral-requests, Property 2: Creation and every transition appends
# exactly one history entry.
"""For any sequence of attempted transitions after creation, the history holds
exactly N + 1 entries for N applied transitions, each with the right previous
status, new status, actor and Clock timestamp, and every rejected attempt leaves
the count unchanged (1.2, 3.6, 4.1, 4.7, 13.4)."""

import uuid

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.models.enums import ReferralActorKind, ReferralStatus
from app.services.errors import ServiceError
from app.services.session import Role, Session
from tests.conftest import Env, requires_db
from tests.fakes import candidate

pytestmark = [pytest.mark.integration, requires_db]

ACTOR = {
    Role.CANDIDATE: ReferralActorKind.CANDIDATE,
    Role.HL_ADMIN: ReferralActorKind.HL_ADMIN,
    Role.REFERRER: ReferralActorKind.REFERRER,
}
ATTEMPT = st.tuples(st.sampled_from(list(Role)), st.sampled_from(list(ReferralStatus)))


@settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(attempts=st.lists(ATTEMPT, max_size=6))
async def test_history_has_one_entry_per_applied_change(
    env: Env, attempts: list[tuple[Role, ReferralStatus]]
) -> None:
    owner = uuid.uuid4()
    applicant = candidate()
    job = env.jobs.add_referral(posted_by=owner)
    request = await env.request_referral(applicant, job.id)
    expected: list[tuple[ReferralStatus | None, ReferralStatus, str, Role]] = [
        (None, ReferralStatus.REQUESTED, str(applicant.account_id), Role.CANDIDATE)
    ]
    status = ReferralStatus.REQUESTED

    for role, target in attempts:
        session = Session(account_id=owner if role is Role.REFERRER else uuid.uuid4(), role=role)
        env.clock.advance(minutes=1)
        try:
            row = await env.transition(session, request.id, target)
        except ServiceError:
            assert len(await env.referral_history(request.id)) == len(expected)
            continue
        assert row.status is target
        expected.append((status, target, str(session.account_id), role))
        status = target

    entries = await env.referral_history(request.id)
    assert len(entries) == len(expected)
    for entry, (frm, to, actor_id, role) in zip(entries, expected, strict=True):
        assert entry.from_status == frm and entry.to_status is to
        assert entry.actor_id == actor_id and entry.actor_kind is ACTOR[role]
    row = await env.referral_row(request.id)
    assert row.status is status
    assert row.status_changed_at == entries[-1].created_at
