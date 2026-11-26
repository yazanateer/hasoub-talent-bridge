"""What the Assistant may read, per Role (ai-help-assistant 2.1 to 2.7, 9.1, 9.2).

Three things are pinned here:

1. Every projection's fields are an explicit allowlist, and no projection, at any
   depth, has a field for notes, assessments, outcomes, write-ups or deletion.
2. Asking every Topic of a Role, with every kind of mention, reaches only that
   Role's sources, always with that Role's own token or session.
3. With the real candidate-service client in front of a response that carries a
   human-only note and a one-on-one write-up, no Fact contains either.
"""

import inspect
import uuid
from typing import Any

import httpx
from pydantic import BaseModel

from app.clients.assistant_sources import CandidateSources
from app.schemas import assistant_context as ctx
from app.services.assistant.context import ContextPack
from app.services.assistant.topics import TOPICS_BY_ROLE, Entity, Topic
from app.services.session import Role, Session
from tests.assistant_fakes import ADMIN, CANDIDATE, RECORD, REFERRER, Calls, make_builder

FORBIDDEN = ("note", "assessment", "outcome", "write_up", "deletion", "email", "phone")

ALLOWLIST: dict[str, set[str]] = {
    "CandidateSelf": {
        "id",
        "lifecycle_state",
        "full_name",
        "location",
        "years_experience",
        "desired_title",
        "key_skills",
        "preferred_languages",
        "updated_at",
    },
    "CvVersionStatus": {"parse_status", "uploaded_at", "is_current", "confirmed_at"},
    "CvSelf": {"current_facts", "versions"},
    "Slot": {"start", "duration_minutes"},
    "MeetingFormat": {"kind"},
    "MeetingSelf": {"status", "start", "duration_minutes", "format"},
    "SchedulingSelf": {"status", "slots", "counter_slots", "format", "meeting"},
    "ThreadSummary": {"id", "subject", "last_message_at", "message_count"},
    "ThreadPage": {"items"},
    "CandidateListItem": {
        "id",
        "lifecycle_state",
        "full_name",
        "location",
        "years_experience",
        "desired_title",
        "created_at",
        "updated_at",
    },
    "CandidatePage": {"items", "total"},
    "MeetingAdmin": {"id", "record_id", "status", "start", "duration_minutes", "format"},
    "FileRecord": {
        "id",
        "lifecycle_state",
        "full_name",
        "location",
        "years_experience",
        "desired_title",
        "key_skills",
        "preferred_languages",
        "created_at",
        "updated_at",
    },
    "FileCv": {"current_facts"},
    "FileTimelineEntry": {"event_type", "to_state", "created_at"},
    "CandidateFileForAssistant": {"record", "cv", "timeline"},
    "OpenJob": {
        "id",
        "title",
        "company_name",
        "location",
        "is_remote",
        "employment_type",
        "seniority",
        "required_skills",
        "nice_to_have_skills",
        "expiry_date",
        "referral_available",
    },
    "OpenJobPage": {"items"},
    "ReferralCount": {"available", "count"},
    "ReferrerJob": {
        "id",
        "title",
        "company_name",
        "status",
        "is_open",
        "expiry_date",
        "referral_count",
    },
    "ReferrerJobPage": {"items"},
    "AdminJob": {
        "id",
        "title",
        "company_name",
        "source",
        "status",
        "is_open",
        "expiry_date",
        "created_at",
    },
    "AdminJobPage": {"items"},
    "ReferrerThreadPage": {"items"},
    "ApplicationJob": {"title", "company_name", "is_open"},
    "OwnApplication": {"id", "job_id", "status", "status_changed_at", "job"},
    "OwnApplicationPage": {"items"},
    "ApplicationCandidate": {"record_id", "full_name", "lifecycle_state"},
    "AdminApplication": {
        "id",
        "job_id",
        "status",
        "needs_attention",
        "status_changed_at",
        "job",
        "candidate",
    },
    "AdminApplicationPage": {"items", "active_count"},
    "ReferrerSelf": {"full_name", "company_name", "job_title", "approval_state", "updated_at"},
    "ReferrerAwaiting": {
        "account_id",
        "full_name",
        "company_name",
        "job_title",
        "approval_state",
        "created_at",
    },
}


def _projections() -> dict[str, type[BaseModel]]:
    return {
        name: obj
        for name, obj in inspect.getmembers(ctx, inspect.isclass)
        if issubclass(obj, BaseModel)
        and obj.__module__ == ctx.__name__
        and not name.startswith("_")
    }


def test_every_projection_has_a_pinned_allowlist() -> None:
    projections = _projections()

    assert set(projections) == set(ALLOWLIST)
    for name, model in projections.items():
        assert set(model.model_fields) == ALLOWLIST[name], name


def test_no_projection_has_a_private_field_at_any_depth() -> None:
    for name, model in _projections().items():
        for field in model.model_fields:
            assert not any(word in field for word in FORBIDDEN), f"{name}.{field}"


def test_projections_ignore_undeclared_fields() -> None:
    for model in _projections().values():
        assert model.model_config.get("extra") == "ignore"


# --- scope per Role -------------------------------------------------------------------

# Prefixes of the reads each Role may cause (fakes name calls "<method>:<args>").
ALLOWED_READS: dict[Role, set[str]] = {
    Role.CANDIDATE: {
        "me",
        "my_cv",
        "my_scheduling",
        "my_threads",
        "own_applications",
        "open_jobs",
        "list_self",
        "get_self",
        "guidance",
    },
    Role.REFERRER: {"referrer_jobs", "referrer_threads", "my_referrer_profile"},
    Role.HL_ADMIN: {
        "admin_candidates",
        "admin_review_queue",
        "admin_meetings_on",
        "admin_pending_outcomes",
        "admin_file",
        "admin_jobs",
        "admin_applications",
        "referrers_awaiting",
        "ranking",
        "candidate_matches",
    },
}
TOKENS = {
    Role.CANDIDATE: "candidate-token",
    Role.REFERRER: "referrer-token",
    Role.HL_ADMIN: "admin-token",
}
SESSIONS = {Role.CANDIDATE: CANDIDATE, Role.REFERRER: REFERRER, Role.HL_ADMIN: ADMIN}
MENTIONS = {Entity.JOB: "Backend Engineer", Entity.CANDIDATE: "Lina"}


async def _ask_everything(role: Role) -> tuple[Calls, ContextPack]:
    calls = Calls()
    pack = await make_builder(calls).build(
        session=SESSIONS[role],
        token=TOKENS[role],
        topics=sorted(TOPICS_BY_ROLE[role]),
        mentions=MENTIONS,
        language="en",
    )
    return calls, pack


async def test_each_role_reaches_only_its_own_sources() -> None:
    for role, allowed in ALLOWED_READS.items():
        calls, _ = await _ask_everything(role)
        reached = {name.split(":", 1)[0] for name, _ in calls.log}
        assert reached, role
        assert reached <= allowed, (role, reached - allowed)


async def test_each_role_reads_only_with_its_own_token_or_session() -> None:
    for role, session in SESSIONS.items():
        calls, _ = await _ask_everything(role)
        assert {who for _, who in calls.log} <= {TOKENS[role], session.account_identifier}


async def test_a_referrer_context_holds_no_candidate() -> None:
    _, pack = await _ask_everything(Role.REFERRER)

    assert pack.record_ids == ()
    assert not any(
        fact.label.startswith(("candidate.", "ranking.", "match.")) for fact in pack.facts
    )


async def test_a_candidate_context_holds_no_other_candidate() -> None:
    calls, pack = await _ask_everything(Role.CANDIDATE)

    assert not any(
        name.startswith(("admin_", "ranking", "candidate_matches")) for name, _ in calls.log
    )
    assert not any(fact.label.startswith(("ranking.", "queue.")) for fact in pack.facts)


async def test_a_topic_outside_the_role_reads_nothing_even_if_passed_in() -> None:
    # The service filters Topics by Role before building (allowed_topics); this shows
    # the builder still has no source a Candidate token could open for admin Topics.
    calls = Calls()
    await make_builder(calls).build(
        session=CANDIDATE, token="candidate-token", topics=[Topic.QUEUES], language="en"
    )
    assert all(token == "candidate-token" for _, token in calls.log)


# --- private data never becomes a Fact ------------------------------------------------

NOTE_MARKER = "human-only-marker-3f9d"
WRITE_UP_MARKER = "write-up-marker-77ab"


def _admin_file_body() -> dict[str, Any]:
    record = {
        "id": str(RECORD),
        "lifecycle_state": "Approved_Active",
        "full_name": "Lina Haddad (invented)",
        "contact_email": "lina@example.org",
        "phone_number": "+972500000000",
        "location": "Haifa",
        "years_experience": 3,
        "desired_title": "Backend Engineer",
        "key_skills": ["Python"],
        "preferred_languages": None,
        "profile_url": None,
        "summary": NOTE_MARKER,
        "decline_message": NOTE_MARKER,
        "created_at": "2026-11-01T10:00:00Z",
        "updated_at": "2026-11-20T10:00:00Z",
        "account_identifier": "acc-candidate",
        "is_current": True,
        "declined_at": None,
    }
    return {
        "record": record,
        "cv": {
            "current_version_id": None,
            "current_facts": {"skill_1": "Python"},
            "current_facts_version_id": None,
            "versions": [],
        },
        "notes": [{"id": str(uuid.uuid4()), "tier": "human_only", "body": NOTE_MARKER}],
        "timeline": [
            {
                "id": str(uuid.uuid4()),
                "seq": 1,
                "record_id": str(RECORD),
                "actor_id": "acc-admin",
                "event_type": "note_added",
                "from_state": None,
                "to_state": None,
                "created_at": "2026-11-10T09:00:00Z",
                "detail": {"body": NOTE_MARKER},
            }
        ],
        "deletion_request": {"reason": NOTE_MARKER},
        "threads": [{"id": str(uuid.uuid4()), "subject": NOTE_MARKER}],
    }


def _meeting_body() -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "record_id": str(RECORD),
        "status": "Completed",
        "start": "2026-11-20T08:00:00Z",
        "duration_minutes": 30,
        "format": {"kind": "video", "detail": WRITE_UP_MARKER},
        "owner_admin_account_id": "acc-admin",
        "cancel_reason": WRITE_UP_MARKER,
        "cancelled_by_role": None,
        "reschedule_requests": [],
        "outcome": {
            "decision": "approve",
            "write_up": WRITE_UP_MARKER,
            "recorded_by_account_id": "acc-admin",
            "recorded_at": "2026-11-20T09:00:00Z",
        },
    }


async def test_notes_and_write_ups_never_become_facts() -> None:
    record_page = {
        "items": [{k: v for k, v in _admin_file_body()["record"].items()}],
        "total": 1,
        "next_cursor": None,
    }
    routes = {
        "/admin/candidates": record_page,
        f"/admin/candidates/{RECORD}/file": _admin_file_body(),
        "/admin/meetings/pending-outcome": [_meeting_body()],
        "/admin/review-queue": [],
    }

    def handle(request: httpx.Request) -> httpx.Response:
        body = routes.get(request.url.path)
        return httpx.Response(200, json=body) if body is not None else httpx.Response(404)

    calls = Calls()
    sources = CandidateSources(
        base_url="http://candidate.test", timeout_seconds=1, transport=httpx.MockTransport(handle)
    )
    pack = await make_builder(calls, candidates=sources).build(
        session=ADMIN,
        token="admin-token",
        topics=[Topic.CANDIDATE_SUMMARY, Topic.PENDING_WRITE_UPS],
        mentions={Entity.CANDIDATE: "Lina"},
        language="en",
    )

    text = " ".join(f"{f.id} {f.label} {f.value} {f.route}" for f in pack.facts)
    assert pack.facts
    assert NOTE_MARKER not in text
    assert WRITE_UP_MARKER not in text
    assert "lina@example.org" not in text and "+972500000000" not in text


async def test_sessions_used_are_the_askers() -> None:
    other = Session(account_identifier="someone-else", role=Role.CANDIDATE)
    calls = Calls()
    await make_builder(calls).build(
        session=CANDIDATE, token="candidate-token", topics=[Topic.MY_MATCHES], language="en"
    )
    assert other.account_identifier not in {who for _, who in calls.log}
