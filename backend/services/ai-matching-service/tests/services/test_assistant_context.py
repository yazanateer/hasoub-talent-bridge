"""ContextBuilder (ai-help-assistant task 2.4), with fake sources and services.

The fakes (tests/assistant_fakes.py) record every call, so these tests show which
reads a Topic makes, with which token, and what Facts come back. Per-Role scope
across the whole catalog is tested in tests/services/test_assistant_scope.py.
"""

from typing import Any

import pytest

from app.services.assistant.context import ContextBuilder, ContextPack, Fact
from app.services.assistant.topics import Entity, Topic
from tests.assistant_fakes import (
    ADMIN,
    CANDIDATE,
    JOB,
    RECORD,
    REFERRER,
    Calls,
    FakeCandidates,
    FakeIdentity,
    FakeMatches,
    make_builder,
)


def _builder(calls: Calls, **overrides: Any) -> ContextBuilder:
    return make_builder(calls, **overrides)


def _values(pack: ContextPack, label: str) -> list[str]:
    return [fact.value for fact in pack.facts if fact.label == label]


async def test_next_step_points_to_the_page_for_the_state() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=CANDIDATE, token="cand-token", topics=[Topic.MY_NEXT_STEP], language="en"
    )

    (next_step,) = [f for f in pack.facts if f.label == "candidate.next_step"]
    assert (next_step.value, next_step.route) == ("Under_Review", "/candidate/cv")
    assert calls.log == [("me", "cand-token")]


async def test_every_fact_has_an_id_topic_and_route() -> None:
    pack = await _builder(Calls()).build(
        session=CANDIDATE,
        token="t",
        topics=[Topic.MY_PROFILE, Topic.MY_CV, Topic.MY_APPLICATIONS],
        language="en",
    )

    assert pack.facts
    assert all(
        isinstance(f, Fact) and f.id.startswith(f.topic.value) and f.route for f in pack.facts
    )
    assert len({f.id for f in pack.facts}) == len(pack.facts)


async def test_matches_and_guidance_come_from_this_services_own_layer() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=CANDIDATE, token="t", topics=[Topic.MY_MATCHES, Topic.MY_GUIDANCE], language="en"
    )

    assert _values(pack, "match.band") == ["Possible_Fit"]
    assert _values(pack, "match.score") == ["61"]
    assert _values(pack, "guidance.tip") == ["Say where you used Python"]
    assert ("list_self", "acc-candidate") in calls.log
    assert str(JOB) in pack.job_ids


async def test_a_match_for_a_named_job_resolves_against_open_jobs() -> None:
    calls = Calls()
    await _builder(calls).build(
        session=CANDIDATE,
        token="t",
        topics=[Topic.MY_MATCHES],
        mentions={Entity.JOB: "backend engineer"},
        language="en",
    )

    assert ("open_jobs:backend engineer", "t") in calls.log
    assert (f"get_self:{JOB}", "acc-candidate") in calls.log


async def test_an_ambiguous_job_mention_resolves_to_nothing() -> None:
    calls = Calls()
    builder = _builder(calls)
    assert await builder.resolve_job(session=CANDIDATE, token="t", mention="backend") is None
    assert (
        await builder.resolve_job(session=REFERRER, token="t", mention="Backend Engineer") is None
    )


async def test_unconfirmed_cv_says_so_and_links_to_the_cv_page() -> None:
    pack = await _builder(Calls(), matches=FakeMatches(Calls(), confirmed=False)).build(
        session=CANDIDATE, token="t", topics=[Topic.MY_MATCHES], language="en"
    )
    (fact,) = pack.facts
    assert (fact.label, fact.route) == ("match.cv_not_confirmed", "/candidate/cv")


async def test_referrer_counts_never_name_a_candidate() -> None:
    pack = await _builder(Calls()).build(
        session=REFERRER,
        token="ref-token",
        topics=[Topic.MY_REFERRAL_COUNTS, Topic.MY_REFERRER_STATUS],
        language="en",
    )

    assert _values(pack, "job.referred_count") == ["1"]
    assert _values(pack, "referrer.state") == ["Approved"]
    assert pack.record_ids == ()


async def test_admin_queues_count_each_queue() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=ADMIN, token="admin-token", topics=[Topic.QUEUES], language="en"
    )

    assert _values(pack, "queue.new_registrations") == ["1"]
    assert _values(pack, "queue.referrers_pending") == ["1"]
    assert {token for _, token in calls.log} == {"admin-token"}


async def test_meetings_today_use_the_jerusalem_day_and_offset() -> None:
    calls = Calls()
    await _builder(calls).build(session=ADMIN, token="a", topics=[Topic.MEETINGS], language="en")

    assert ("admin_meetings_on:2026-11-26:120", "a") in calls.log


async def test_candidate_summary_reads_the_file_for_one_named_candidate() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=ADMIN,
        token="a",
        topics=[Topic.CANDIDATE_SUMMARY],
        mentions={Entity.CANDIDATE: "Lina"},
        language="en",
    )

    assert (f"admin_file:{RECORD}", "a") in calls.log
    assert _values(pack, "candidate.state") == ["Approved_Active"]
    assert pack.record_ids == (str(RECORD),)


async def test_an_unknown_candidate_reads_no_file() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=ADMIN,
        token="a",
        topics=[Topic.CANDIDATE_SUMMARY],
        mentions={Entity.CANDIDATE: "nobody"},
        language="en",
    )

    assert not any(name.startswith("admin_file") for name, _ in calls.log)
    assert _values(pack, "candidate.not_found") == ["true"]


async def test_job_ranking_names_band_and_score() -> None:
    pack = await _builder(Calls()).build(
        session=ADMIN,
        token="a",
        topics=[Topic.JOB_RANKING],
        mentions={Entity.JOB: "Backend Engineer"},
        language="en",
    )

    assert _values(pack, "ranking.band") == ["Recommended"]
    assert _values(pack, "ranking.score") == ["95"]
    assert all(
        f.route == f"/admin/jobs/{JOB}/ranking"
        for f in pack.facts
        if f.label.startswith("ranking.")
    )


async def test_a_failed_source_marks_its_topic_and_the_rest_still_answers() -> None:
    calls = Calls()
    pack = await _builder(calls, candidates=FakeCandidates(calls, fail=True)).build(
        session=CANDIDATE, token="t", topics=[Topic.MY_STATUS, Topic.MY_APPLICATIONS], language="en"
    )

    assert pack.unavailable == (Topic.MY_STATUS,)
    assert _values(pack, "application.status") == ["Submitted"]


async def test_a_refused_source_adds_nothing_and_no_marker() -> None:
    calls = Calls()
    pack = await _builder(calls, identity=FakeIdentity(calls, refuse=True)).build(
        session=REFERRER, token="t", topics=[Topic.MY_REFERRER_STATUS], language="en"
    )

    assert pack.facts == ()
    assert pack.unavailable == ()


@pytest.mark.parametrize("topic", [Topic.HOW_IT_WORKS])
async def test_help_only_topics_read_nothing(topic: Topic) -> None:
    calls = Calls()
    pack = await _builder(calls).build(session=CANDIDATE, token="t", topics=[topic], language="en")

    assert pack.facts == ()
    assert calls.log == []
