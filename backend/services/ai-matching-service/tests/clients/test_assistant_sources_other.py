"""job-service, application-service and identity-service sources (task 2.3).

Same approach as tests/clients/test_assistant_sources.py: an httpx MockTransport
stands in for each service; the token is forwarded, only GET is sent, and fields
outside the projections are dropped.
"""

import uuid
from typing import Any

import httpx
import pytest

from app.clients.assistant_sources import (
    ApplicationSources,
    IdentitySources,
    JobSources,
    SourceRefused,
    SourceUnavailable,
)

JOB_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")
LINK_MARKER = "https://careers.example.org/secret-link"
EMAIL_MARKER = "referrer-private@example.org"


def _transport(routes: dict[str, httpx.Response], seen: list[httpx.Request]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return routes.get(request.url.path, httpx.Response(404))

    return httpx.MockTransport(handle)


def _ok(body: Any) -> httpx.Response:
    return httpx.Response(200, json=body)


CANDIDATE_JOB: dict[str, Any] = {
    "id": str(JOB_ID),
    "title": "Backend Engineer (invented)",
    "company_name": "Example Cloud Ltd",
    "location": "Haifa",
    "is_remote": False,
    "employment_type": "full_time",
    "seniority": "mid",
    "description": "Long description.",
    "required_skills": ["Python"],
    "nice_to_have_skills": ["Docker"],
    "salary": None,
    "application_link": LINK_MARKER,
    "source": "hl",
    "expiry_date": "2027-01-25",
    "referral_available": True,
}

REFERRER_JOB: dict[str, Any] = {
    **CANDIDATE_JOB,
    "posted_by": str(uuid.uuid4()),
    "status": "Open",
    "is_open": True,
    "revision": 1,
    "created_at": "2026-11-01T10:00:00Z",
    "updated_at": "2026-11-01T10:00:00Z",
    "allowed_transitions": ["Paused"],
    "referral_count": {"available": True, "count": 1},
}


async def test_open_jobs_forward_the_token_and_drop_the_application_link() -> None:
    seen: list[httpx.Request] = []
    jobs = JobSources(
        base_url="http://job.test",
        timeout_seconds=1,
        transport=_transport(
            {"/candidate/jobs": _ok({"items": [CANDIDATE_JOB], "next_cursor": None})}, seen
        ),
    )

    result = await jobs.open_jobs("candidate-token", query="python")

    assert seen[0].method == "GET"
    assert seen[0].headers["Authorization"] == "Bearer candidate-token"
    assert seen[0].url.params["q"] == "python"
    assert [job.title for job in result] == ["Backend Engineer (invented)"]
    assert LINK_MARKER not in result[0].model_dump_json()
    assert "Long description." not in result[0].model_dump_json()


async def test_referrer_jobs_keep_the_count_only() -> None:
    seen: list[httpx.Request] = []
    jobs = JobSources(
        base_url="http://job.test",
        timeout_seconds=1,
        transport=_transport(
            {"/referrer/jobs": _ok({"items": [REFERRER_JOB], "next_cursor": None})}, seen
        ),
    )

    (job,) = await jobs.referrer_jobs("referrer-token")

    assert (job.referral_count.available, job.referral_count.count) == (True, 1)
    assert set(type(job).model_fields) == {
        "id",
        "title",
        "company_name",
        "status",
        "is_open",
        "expiry_date",
        "referral_count",
    }


async def test_admin_jobs_pass_status_and_query() -> None:
    seen: list[httpx.Request] = []
    item = {
        "id": str(JOB_ID),
        "title": "Backend Engineer (invented)",
        "company_name": "Example Cloud Ltd",
        "source": "referral",
        "status": "Open",
        "is_open": True,
        "posted_by": str(uuid.uuid4()),
        "expiry_date": "2027-01-25",
        "created_at": "2026-11-01T10:00:00Z",
        "revision": 1,
        "referrer": {"full_name": "Rami (invented)", "company_name": "Example Cloud Ltd"},
    }
    jobs = JobSources(
        base_url="http://job.test",
        timeout_seconds=1,
        transport=_transport({"/admin/jobs": _ok({"items": [item], "next_cursor": None})}, seen),
    )

    result = await jobs.admin_jobs("admin-token", status="Open", query="backend")

    assert (seen[0].url.params["status"], seen[0].url.params["q"]) == ("Open", "backend")
    assert result[0].source == "referral"


async def test_own_applications_keep_status_and_job_title() -> None:
    seen: list[httpx.Request] = []
    body = {
        "items": [
            {
                "id": str(uuid.uuid4()),
                "job_id": str(JOB_ID),
                "status": "Submitted",
                "created_at": "2026-11-20T10:00:00Z",
                "status_changed_at": "2026-11-21T10:00:00Z",
                "allowed_statuses": ["Interviewing"],
                "job": {
                    "title": "Backend Engineer (invented)",
                    "company_name": "Example Cloud Ltd",
                    "is_open": True,
                },
                "job_details_available": True,
            }
        ],
        "next_cursor": None,
    }
    applications = ApplicationSources(
        base_url="http://application.test",
        timeout_seconds=1,
        transport=_transport({"/candidate/applications": _ok(body)}, seen),
    )

    (application,) = await applications.own_applications("candidate-token")

    assert application.status == "Submitted"
    assert application.job is not None and application.job.title == "Backend Engineer (invented)"


async def test_admin_applications_pass_filters_and_drop_account_ids() -> None:
    seen: list[httpx.Request] = []
    account = str(uuid.uuid4())
    body = {
        "items": [
            {
                "id": str(uuid.uuid4()),
                "job_id": str(JOB_ID),
                "candidate_account_id": account,
                "status": "Submitted",
                "needs_attention": True,
                "created_at": "2026-11-01T10:00:00Z",
                "status_changed_at": "2026-11-05T10:00:00Z",
                "submission_marker_at": None,
                "job": None,
                "job_details_available": False,
                "candidate": {
                    "record_id": str(uuid.uuid4()),
                    "full_name": "Lina (invented)",
                    "lifecycle_state": "Approved_Active",
                },
                "candidate_details_available": True,
            }
        ],
        "next_cursor": None,
        "active_count": 1,
    }
    applications = ApplicationSources(
        base_url="http://application.test",
        timeout_seconds=1,
        transport=_transport({"/admin/applications": _ok(body)}, seen),
    )

    page = await applications.admin_applications("admin-token", needs_attention=True, job_id=JOB_ID)

    assert (seen[0].url.params["needs_attention"], seen[0].url.params["job_id"]) == (
        "true",
        str(JOB_ID),
    )
    assert page.active_count == 1
    assert account not in page.model_dump_json()


async def test_referrer_profile_and_queue_drop_email_and_decision_ids() -> None:
    seen: list[httpx.Request] = []
    profile = {
        "full_name": "Rami (invented)",
        "company_name": "Example Cloud Ltd",
        "job_title": "Senior Engineer",
        "profile_url": None,
        "approval_state": "Approved",
        "created_at": "2026-11-01T10:00:00Z",
        "updated_at": "2026-11-02T10:00:00Z",
    }
    queue = [
        {
            "account_id": str(uuid.uuid4()),
            "email": EMAIL_MARKER,
            "full_name": "Tamar (invented)",
            "company_name": "Sample Systems",
            "job_title": "Engineering Manager",
            "profile_url": None,
            "approval_state": "Pending_Approval",
            "decline_message": None,
            "created_at": "2026-11-20T10:00:00Z",
            "decided_at": None,
            "decided_by": None,
        }
    ]
    identity = IdentitySources(
        base_url="http://identity.test",
        timeout_seconds=1,
        transport=_transport(
            {"/referrers/me/profile": _ok(profile), "/admin/referrers/queue": _ok(queue)}, seen
        ),
    )

    me = await identity.my_referrer_profile("referrer-token")
    awaiting = await identity.referrers_awaiting("admin-token")

    assert me is not None and me.approval_state == "Approved"
    assert [r.full_name for r in awaiting] == ["Tamar (invented)"]
    assert EMAIL_MARKER not in awaiting[0].model_dump_json()


async def test_a_referrer_without_a_profile_is_none() -> None:
    identity = IdentitySources(
        base_url="http://identity.test", timeout_seconds=1, transport=_transport({}, [])
    )
    assert await identity.my_referrer_profile("t") is None


@pytest.mark.parametrize("status", [401, 403])
async def test_a_candidate_token_on_an_admin_list_is_refused(status: int) -> None:
    applications = ApplicationSources(
        base_url="http://application.test",
        timeout_seconds=1,
        transport=_transport({"/admin/applications": httpx.Response(status)}, []),
    )
    with pytest.raises(SourceRefused):
        await applications.admin_applications("candidate-token")


async def test_a_server_error_is_unavailable() -> None:
    jobs = JobSources(
        base_url="http://job.test",
        timeout_seconds=1,
        transport=_transport({"/referrer/jobs": httpx.Response(503)}, []),
    )
    with pytest.raises(SourceUnavailable):
        await jobs.referrer_jobs("referrer-token")
