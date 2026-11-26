"""candidate-service sources of the Assistant (ai-help-assistant task 2.2).

An httpx MockTransport stands in for candidate-service, so these run without a
network or a database. Contract tests against the published schemas, and the
scope tests per Role, come with task 2.5.
"""

import json
import uuid
from datetime import date
from typing import Any

import httpx
import pytest

from app.clients.assistant_sources import CandidateSources, SourceRefused, SourceUnavailable

RECORD_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
NOTE_MARKER = "human-only-marker-9c2e"
WRITE_UP_MARKER = "write-up-marker-41aa"

RECORD: dict[str, Any] = {
    "id": str(RECORD_ID),
    "lifecycle_state": "Approved_Active",
    "full_name": "Lina Haddad (invented)",
    "contact_email": "lina@example.org",
    "phone_number": "+972500000000",
    "location": "Haifa",
    "years_experience": 3,
    "desired_title": "Backend Engineer",
    "key_skills": ["Python", "FastAPI"],
    "preferred_languages": ["Arabic", "English"],
    "profile_url": None,
    "summary": "Builds APIs.",
    "decline_message": None,
    "created_at": "2026-11-01T10:00:00Z",
    "updated_at": "2026-11-20T10:00:00Z",
    "account_identifier": "acc-candidate",
    "is_current": True,
    "declined_at": None,
}

ADMIN_FILE: dict[str, Any] = {
    "record": RECORD,
    "cv": {
        "current_version_id": None,
        "current_facts": {"skill_1": "Python"},
        "current_facts_version_id": None,
        "versions": [],
    },
    "notes": [
        {"id": str(uuid.uuid4()), "tier": "human_only", "body": NOTE_MARKER},
        {"id": str(uuid.uuid4()), "tier": "ai_usable", "body": "ai usable note"},
    ],
    "timeline": [
        {
            "id": str(uuid.uuid4()),
            "seq": 1,
            "record_id": str(RECORD_ID),
            "actor_id": "acc-admin",
            "event_type": "lifecycle_transition",
            "from_state": "Under_Review",
            "to_state": "Approved_Active",
            "created_at": "2026-11-10T09:00:00Z",
            "detail": {"note": NOTE_MARKER},
        }
    ],
    "deletion_request": {"reason": NOTE_MARKER},
    "threads": [{"id": str(uuid.uuid4()), "subject": NOTE_MARKER}],
}

MEETING: dict[str, Any] = {
    "id": str(uuid.uuid4()),
    "record_id": str(RECORD_ID),
    "status": "Completed",
    "start": "2026-11-20T08:00:00Z",
    "duration_minutes": 30,
    "format": {"kind": "video", "detail": "https://meet.example.org/x"},
    "owner_admin_account_id": "acc-admin",
    "cancel_reason": None,
    "cancelled_by_role": None,
    "reschedule_requests": [],
    "outcome": {
        "decision": "approve",
        "write_up": WRITE_UP_MARKER,
        "recorded_by_account_id": "acc-admin",
        "recorded_at": "2026-11-20T09:00:00Z",
    },
}


class Recorder:
    def __init__(self, routes: dict[str, httpx.Response]) -> None:
        self.routes = routes
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.routes.get(request.url.path, httpx.Response(404))


def _sources(recorder: Any) -> CandidateSources:
    return CandidateSources(
        base_url="http://candidate.test",
        timeout_seconds=1,
        transport=httpx.MockTransport(recorder),
    )


def _ok(body: Any) -> httpx.Response:
    return httpx.Response(200, json=body)


async def test_calls_carry_the_askers_token_and_only_get() -> None:
    recorder = Recorder({"/candidates/me": _ok(RECORD)})
    await _sources(recorder).me("candidate-token")

    (request,) = recorder.requests
    assert request.method == "GET"
    assert request.headers["Authorization"] == "Bearer candidate-token"


async def test_projection_keeps_no_contact_details() -> None:
    me = await _sources(Recorder({"/candidates/me": _ok(RECORD)})).me("t")

    assert me is not None
    dumped = me.model_dump_json()
    assert "lina@example.org" not in dumped
    assert "+972500000000" not in dumped
    assert me.full_name == "Lina Haddad (invented)"


async def test_admin_file_drops_notes_deletion_threads_and_timeline_detail() -> None:
    recorder = Recorder({f"/admin/candidates/{RECORD_ID}/file": _ok(ADMIN_FILE)})
    file = await _sources(recorder).admin_file("admin-token", RECORD_ID)

    assert file is not None
    assert NOTE_MARKER not in file.model_dump_json()
    assert "ai usable note" not in file.model_dump_json()
    assert file.cv.current_facts == {"skill_1": "Python"}
    assert [entry.to_state for entry in file.timeline] == ["Approved_Active"]


async def test_meetings_drop_the_outcome_write_up() -> None:
    recorder = Recorder({"/admin/meetings/pending-outcome": _ok([MEETING])})
    meetings = await _sources(recorder).admin_pending_outcomes("admin-token")

    assert len(meetings) == 1
    assert WRITE_UP_MARKER not in meetings[0].model_dump_json()
    assert "meet.example.org" not in meetings[0].model_dump_json()


async def test_meetings_on_a_day_send_the_day_and_offset() -> None:
    recorder = Recorder({"/admin/meetings": _ok([MEETING])})
    await _sources(recorder).admin_meetings_on(
        "admin-token", day=date(2026, 11, 26), utc_offset_minutes=120
    )

    params = recorder.requests[0].url.params
    assert (params["day"], params["utc_offset_minutes"]) == ("2026-11-26", "120")


async def test_admin_candidates_pass_filters() -> None:
    recorder = Recorder(
        {"/admin/candidates": _ok({"items": [RECORD], "total": 1, "next_cursor": None})}
    )
    page = await _sources(recorder).admin_candidates(
        "admin-token", state="Registered", name_contains="Lina"
    )

    params = recorder.requests[0].url.params
    assert (params["state"], params["q"], params["limit"]) == ("Registered", "Lina", "25")
    assert page.total == 1


async def test_a_missing_record_is_none() -> None:
    assert await _sources(Recorder({})).me("t") is None
    assert await _sources(Recorder({})).my_scheduling("t") is None
    assert await _sources(Recorder({})).admin_file("t", RECORD_ID) is None


@pytest.mark.parametrize("status", [401, 403])
async def test_a_refusal_is_refused(status: int) -> None:
    recorder = Recorder({"/admin/review-queue": httpx.Response(status)})
    with pytest.raises(SourceRefused):
        await _sources(recorder).admin_review_queue("candidate-token")


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500),
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json={"x": 1}),
    ],
)
async def test_errors_and_bad_bodies_are_unavailable(response: httpx.Response) -> None:
    recorder = Recorder({"/admin/review-queue": response})
    with pytest.raises(SourceUnavailable):
        await _sources(recorder).admin_review_queue("admin-token")


async def test_a_timeout_is_unavailable_and_hides_the_address() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    with pytest.raises(SourceUnavailable) as raised:
        await _sources(timeout).me("t")
    assert "candidate.test" not in str(raised.value)


async def test_threads_are_titles_only() -> None:
    page = {
        "items": [
            {
                "id": str(uuid.uuid4()),
                "subject": "About my CV",
                "created_at": "2026-11-01T10:00:00Z",
                "last_message_at": "2026-11-02T10:00:00Z",
                "message_count": 3,
                "last_message_preview": "body text",
            }
        ]
    }
    threads = await _sources(Recorder({"/candidates/me/threads": _ok(page)})).my_threads("t")

    assert [thread.subject for thread in threads] == ["About my CV"]
    assert "body text" not in json.dumps([t.model_dump(mode="json") for t in threads])
