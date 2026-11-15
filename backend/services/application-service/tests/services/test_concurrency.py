"""Concurrent status changes: at most one applied, one timeline row each (3.8)."""

import asyncio

import pytest

from app.models.enums import ApplicationStatus
from app.services.errors import TransitionNotPermitted
from tests.conftest import Env, requires_db
from tests.fakes import admin, candidate

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus


async def test_two_different_self_reports_apply_exactly_one(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED, S.INTERVIEWING, S.OFFER)

    # Both are allowed from Offer and both are terminal, so only one can win.
    results = await asyncio.gather(
        env.report(me, application_id, S.HIRED),
        env.report(me, application_id, S.DECLINED_BY_CANDIDATE),
        return_exceptions=True,
    )

    applied = [r for r in results if not isinstance(r, BaseException)]
    rejected = [r for r in results if isinstance(r, TransitionNotPermitted)]
    assert len(applied) == 1 and len(rejected) == 1
    row = await env.row(application_id)
    assert row.status in (S.HIRED, S.DECLINED_BY_CANDIDATE)
    assert rejected[0].current_status == row.status.value
    assert len(await env.timeline(application_id)) == 5


async def test_many_identical_self_reports_write_one_timeline_row(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me)

    results = await asyncio.gather(
        *(env.report(me, application_id, S.SUBMITTED) for _ in range(10))
    )

    assert {r.status for r in results} == {S.SUBMITTED}
    row = await env.row(application_id)
    assert row.nudge_cycle == 1
    assert len(await env.timeline(application_id)) == 2


async def test_self_report_racing_an_override_leaves_one_status(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED)

    results = await asyncio.gather(
        env.report(me, application_id, S.INTERVIEWING),
        env.override(admin(), application_id, S.WITHDRAWN),
        return_exceptions=True,
    )

    assert not isinstance(results[1], BaseException)  # an override is never refused
    entries = await env.timeline(application_id)
    row = await env.row(application_id)
    applied = 2 if not isinstance(results[0], BaseException) else 1
    assert len(entries) == 2 + applied
    assert row.status is entries[-1].to_status
    # Each entry starts from the status the previous one left.
    for previous, current in zip(entries, entries[1:], strict=False):
        assert current.from_status is previous.to_status
