"""The Topic catalog: what the Assistant may talk about, per Role (design, "Topic catalog").

The model proposes Topics for a Question; only ids in the Asker's Role survive, so
a Question can never pull another Role's data into the context (2.1, 2.3, 2.5,
2.6). Each Topic names the data source the ContextBuilder calls for it; there is
no Topic, and so no source, for data a Role may not see (2.8).

Action intents (apply, approve, close...) are answered with help text and a link
to the page where a person does it; the Assistant never performs them (4.3).
"""

import enum
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.services.session import Role

# The most Topics one Question may draw context from; keeps answers short and cheap.
MAX_TOPICS = 3


class Topic(enum.StrEnum):
    # Candidate
    MY_STATUS = "my_status"
    MY_NEXT_STEP = "my_next_step"
    MY_PROFILE = "my_profile"
    MY_CV = "my_cv"
    MY_APPLICATIONS = "my_applications"
    MY_MATCHES = "my_matches"
    MY_GUIDANCE = "my_guidance"
    MY_MEETING = "my_meeting"
    OPEN_JOBS = "open_jobs"
    # Referrer
    MY_REFERRER_STATUS = "my_referrer_status"
    MY_REFERRAL_JOBS = "my_referral_jobs"
    MY_REFERRAL_COUNTS = "my_referral_counts"
    # Candidate and Referrer
    MY_THREADS = "my_threads"
    # HL_Admin
    QUEUES = "queues"
    NEW_REGISTRATIONS = "new_registrations"
    REVIEW_QUEUE = "review_queue"
    REFERRERS_PENDING = "referrers_pending"
    MEETINGS = "meetings"
    PENDING_WRITE_UPS = "pending_write_ups"
    JOBS = "jobs"
    JOB_RANKING = "job_ranking"
    APPLICATIONS = "applications"
    CANDIDATE_SUMMARY = "candidate_summary"
    CANDIDATE_MATCHES = "candidate_matches"
    # Every Role
    HOW_IT_WORKS = "how_it_works"


class Entity(enum.StrEnum):
    """What a Topic may be about, resolved only against lists the Asker can read."""

    JOB = "job"
    CANDIDATE = "candidate"


TOPICS_BY_ROLE: Mapping[Role, frozenset[Topic]] = {
    Role.CANDIDATE: frozenset(
        {
            Topic.MY_STATUS,
            Topic.MY_NEXT_STEP,
            Topic.MY_PROFILE,
            Topic.MY_CV,
            Topic.MY_APPLICATIONS,
            Topic.MY_MATCHES,
            Topic.MY_GUIDANCE,
            Topic.MY_MEETING,
            Topic.OPEN_JOBS,
            Topic.MY_THREADS,
            Topic.HOW_IT_WORKS,
        }
    ),
    Role.REFERRER: frozenset(
        {
            Topic.MY_REFERRER_STATUS,
            Topic.MY_REFERRAL_JOBS,
            Topic.MY_REFERRAL_COUNTS,
            Topic.MY_THREADS,
            Topic.HOW_IT_WORKS,
        }
    ),
    Role.HL_ADMIN: frozenset(
        {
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
            Topic.HOW_IT_WORKS,
        }
    ),
}

# Topics that may be narrowed to one entity, and whether the entity is required.
TOPIC_ENTITY: Mapping[Topic, tuple[Entity, bool]] = {
    Topic.MY_MATCHES: (Entity.JOB, False),
    Topic.MY_GUIDANCE: (Entity.JOB, False),
    Topic.JOB_RANKING: (Entity.JOB, True),
    Topic.CANDIDATE_SUMMARY: (Entity.CANDIDATE, True),
    Topic.CANDIDATE_MATCHES: (Entity.CANDIDATE, True),
}


def topics_for(role: Role) -> frozenset[Topic]:
    return TOPICS_BY_ROLE[role]


def allowed_topics(role: Role, proposed: Iterable[str]) -> list[Topic]:
    """The proposed Topic ids that exist in the Role's catalog, in order, at most three.

    Unknown ids, ids of another Role and repeats are dropped silently: what the model
    proposes is a suggestion, the catalog is the rule.
    """
    allowed = TOPICS_BY_ROLE[role]
    kept: list[Topic] = []
    for raw in proposed:
        try:
            topic = Topic(raw)
        except ValueError:
            continue
        if topic in allowed and topic not in kept:
            kept.append(topic)
        if len(kept) == MAX_TOPICS:
            break
    return kept


class Action(enum.StrEnum):
    APPLY = "apply"
    WITHDRAW = "withdraw"
    APPROVE = "approve"
    DECLINE = "decline"
    SCHEDULE = "schedule"
    POST = "post"
    CLOSE = "close"


@dataclass(frozen=True)
class ActionGuide:
    """How to answer a request to act: a help entry and, when the Role can act, a page."""

    help_id: str
    route: str | None


# Where each Role does each action itself. A Role that cannot do an action gets
# the help entry that says who does it, and no link.
_ACTION_ROUTES: Mapping[Role, Mapping[Action, str]] = {
    Role.CANDIDATE: {
        Action.APPLY: "/candidate/jobs",
        Action.WITHDRAW: "/candidate/applications",
        Action.SCHEDULE: "/candidate/scheduling",
    },
    Role.REFERRER: {
        Action.POST: "/referrer/jobs/new",
        Action.CLOSE: "/referrer/jobs",
    },
    Role.HL_ADMIN: {
        Action.APPROVE: "/admin/review",
        Action.DECLINE: "/admin/review",
        Action.SCHEDULE: "/admin/scheduling",
        Action.POST: "/admin/jobs/new",
        Action.CLOSE: "/admin/jobs",
        Action.WITHDRAW: "/admin/applications",
    },
}


def action_guide(role: Role, action: Action) -> ActionGuide:
    route = _ACTION_ROUTES[role].get(action)
    if route is None:
        return ActionGuide(help_id=f"action.{action.value}.not_yours", route=None)
    return ActionGuide(help_id=f"action.{action.value}", route=route)
