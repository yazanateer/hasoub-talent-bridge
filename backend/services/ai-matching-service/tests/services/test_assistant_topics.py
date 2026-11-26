"""The Topic catalog (ai-help-assistant task 2.1)."""

import pytest

from app.services.assistant.topics import (
    MAX_TOPICS,
    TOPIC_ENTITY,
    TOPICS_BY_ROLE,
    Action,
    Topic,
    action_guide,
    allowed_topics,
)
from app.services.session import Role

ADMIN_ONLY = {
    Topic.QUEUES,
    Topic.NEW_REGISTRATIONS,
    Topic.REVIEW_QUEUE,
    Topic.REFERRERS_PENDING,
    Topic.MEETINGS,
    Topic.PENDING_WRITE_UPS,
    Topic.JOBS,
    Topic.JOB_RANKING,
    Topic.APPLICATIONS,
    Topic.CANDIDATE_SUMMARY,
    Topic.CANDIDATE_MATCHES,
}


def test_every_topic_belongs_to_some_role() -> None:
    covered = set().union(*TOPICS_BY_ROLE.values())
    assert covered == set(Topic)


def test_every_role_can_ask_how_it_works() -> None:
    assert all(Topic.HOW_IT_WORKS in topics for topics in TOPICS_BY_ROLE.values())


@pytest.mark.parametrize("role", [Role.CANDIDATE, Role.REFERRER])
def test_no_admin_topic_reaches_a_candidate_or_referrer(role: Role) -> None:
    assert TOPICS_BY_ROLE[role].isdisjoint(ADMIN_ONLY)


def test_a_referrer_has_no_topic_about_candidates() -> None:
    # PRD D-7: referrers never see the candidate pool or any one candidate.
    candidate_topics = {
        topic for topic, (entity, _) in TOPIC_ENTITY.items() if entity == "candidate"
    }
    assert TOPICS_BY_ROLE[Role.REFERRER].isdisjoint(candidate_topics)
    assert TOPICS_BY_ROLE[Role.REFERRER].isdisjoint(
        {Topic.MY_MATCHES, Topic.MY_GUIDANCE, Topic.MY_APPLICATIONS, Topic.MY_CV, Topic.OPEN_JOBS}
    )


def test_proposals_outside_the_role_are_dropped() -> None:
    kept = allowed_topics(Role.CANDIDATE, ["candidate_summary", "my_status", "queues"])
    assert kept == [Topic.MY_STATUS]


def test_unknown_ids_and_repeats_are_dropped_and_order_is_kept() -> None:
    kept = allowed_topics(
        Role.HL_ADMIN, ["show_notes", "jobs", "jobs", "queues", "", "JOBS", "how_it_works"]
    )
    assert kept == [Topic.JOBS, Topic.QUEUES, Topic.HOW_IT_WORKS]


def test_at_most_three_topics_are_kept() -> None:
    proposed = [topic.value for topic in sorted(TOPICS_BY_ROLE[Role.HL_ADMIN])]
    assert len(allowed_topics(Role.HL_ADMIN, proposed)) == MAX_TOPICS


@pytest.mark.parametrize(
    ("role", "action", "route"),
    [
        (Role.CANDIDATE, Action.APPLY, "/candidate/jobs"),
        (Role.CANDIDATE, Action.WITHDRAW, "/candidate/applications"),
        (Role.REFERRER, Action.POST, "/referrer/jobs/new"),
        (Role.HL_ADMIN, Action.APPROVE, "/admin/review"),
        (Role.HL_ADMIN, Action.CLOSE, "/admin/jobs"),
    ],
)
def test_an_action_points_to_the_page_where_the_role_does_it(
    role: Role, action: Action, route: str
) -> None:
    guide = action_guide(role, action)
    assert (guide.help_id, guide.route) == (f"action.{action.value}", route)


@pytest.mark.parametrize(
    ("role", "action"),
    [
        (Role.CANDIDATE, Action.APPROVE),
        (Role.REFERRER, Action.APPLY),
        (Role.REFERRER, Action.APPROVE),
        (Role.HL_ADMIN, Action.APPLY),
    ],
)
def test_an_action_the_role_cannot_do_gets_help_and_no_link(role: Role, action: Action) -> None:
    guide = action_guide(role, action)
    assert guide.route is None
    assert guide.help_id == f"action.{action.value}.not_yours"
