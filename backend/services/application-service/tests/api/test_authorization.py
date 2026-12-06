"""The authorization matrix over the real routes and database (Requirement 12)."""

from typing import Any

import pytest
from sqlalchemy import select

from app.clients.candidate import LifecycleState, NoRecord
from app.clients.identity import IdentityUnauthenticatedError, UnrecognizedRoleError
from app.main import create_app
from app.models.application_timeline import ApplicationTimelineEntry
from app.models.enums import ApplicationStatus
from app.services.session import Role
from tests.conftest import Api, requires_db

S = ApplicationStatus


@pytest.mark.integration
@requires_db
async def test_route_by_role_matrix(api: Api) -> None:
    owner = api.sign_in(Role.CANDIDATE)
    me = api.session(owner)
    job = api.env.jobs.add()
    application_id = await api.env.new_application(me, job_id=job.id)

    routes: list[tuple[str, str, dict[str, Any] | None, Role]] = [
        ("POST", "/candidate/applications", {"job_id": str(job.id)}, Role.CANDIDATE),
        ("GET", "/candidate/applications", None, Role.CANDIDATE),
        ("GET", f"/candidate/applications/by-job/{job.id}", None, Role.CANDIDATE),
        ("GET", f"/candidate/applications/{application_id}", None, Role.CANDIDATE),
        ("GET", f"/candidate/applications/{application_id}/history", None, Role.CANDIDATE),
        (
            "POST",
            f"/candidate/applications/{application_id}/status",
            {"status": "Interested"},
            Role.CANDIDATE,
        ),
        ("GET", "/admin/applications", None, Role.HL_ADMIN),
        ("GET", f"/admin/applications/{application_id}", None, Role.HL_ADMIN),
        (
            "POST",
            f"/admin/applications/{application_id}/override",
            {"status": "Interested"},
            Role.HL_ADMIN,
        ),
    ]
    api.env.identity.sessions["disabled"] = IdentityUnauthenticatedError("disabled")
    api.env.identity.sessions["alien"] = UnrecognizedRoleError("alien")
    callers: dict[str, dict[str, str]] = {
        "none": {},
        "invalid": {"Authorization": "Bearer nope"},
        "disabled": {"Authorization": "Bearer disabled"},
        "alien": {"Authorization": "Bearer alien"},
        Role.CANDIDATE.value: owner,
        Role.HL_ADMIN.value: api.sign_in(Role.HL_ADMIN),
        Role.REFERRER.value: api.sign_in(Role.REFERRER),
    }
    for method, path, body, allowed in routes:
        for caller, headers in callers.items():
            response = await api.client.request(method, path, json=body, headers=headers)
            if caller in ("none", "invalid", "disabled"):
                expected = 401
            elif caller == allowed.value:
                expected = 200
            else:
                expected = 403  # wrong role, Referrer, or an unrecognized role
            assert response.status_code == expected, (method, path, caller, response.text)
    # Nothing changed: the only writes above were idempotent no-ops.
    assert (await api.env.row(application_id)).status is S.INTERESTED
    assert len(await api.env.timeline(application_id)) == 1


@pytest.mark.integration
@requires_db
async def test_role_and_account_in_the_body_or_query_are_never_authoritative(api: Api) -> None:
    owner = api.sign_in(Role.CANDIDATE)
    me = api.session(owner)
    application_id = await api.env.new_application(me, S.SUBMITTED)
    stranger = api.sign_in(Role.CANDIDATE)

    # A candidate cannot become an admin, or another candidate, by saying so.
    for body in (
        {"status": "Hired", "role": "HL_Admin"},
        {"status": "Interviewing", "candidate_account_id": str(me.account_id)},
        {"status": "Interviewing", "account_id": str(me.account_id)},
    ):
        response = await api.client.post(
            f"/candidate/applications/{application_id}/status", json=body, headers=stranger
        )
        assert response.status_code == 422
    response = await api.client.post(
        f"/admin/applications/{application_id}/override?role=HL_Admin",
        json={"status": "Hired"},
        headers=owner,
    )
    assert response.status_code == 403
    response = await api.client.post(
        "/candidate/applications",
        json={"job_id": str(api.env.jobs.add().id), "lifecycle_state": "Approved_Active"},
        headers=owner,
    )
    assert response.status_code == 422
    assert (await api.env.row(application_id)).status is S.SUBMITTED


@pytest.mark.integration
@requires_db
async def test_a_referrer_gets_nothing_not_even_a_count(api: Api) -> None:
    referrer = api.sign_in(Role.REFERRER)
    me = api.session(api.sign_in(Role.CANDIDATE))
    job = api.env.jobs.add()
    await api.env.new_application(me, S.SUBMITTED, job_id=job.id)

    for method, path, body in (
        ("GET", "/candidate/applications", None),
        ("GET", "/admin/applications", None),
        ("GET", f"/admin/applications?job_id={job.id}", None),
        ("POST", "/internal/v1/referral-counts", {"job_ids": [str(job.id)]}),
        ("POST", "/internal/v1/applied-jobs", {"account_ids": [str(me.account_id)]}),
        ("POST", "/internal/v1/job-application-counts", {"job_ids": [str(job.id)]}),
        ("POST", "/internal/v1/candidate-activity", {"account_ids": [str(me.account_id)]}),
    ):
        response = await api.client.request(method, path, json=body, headers=referrer)
        assert response.status_code in (401, 403), path
        assert str(me.account_id) not in response.text
        assert "counts" not in response.text and "active_count" not in response.text


def test_openapi_publishes_separate_candidate_and_admin_schemas() -> None:
    schema = create_app().openapi()
    components = set(schema["components"]["schemas"])
    assert {
        "ApplyIn",
        "ApplyResult",
        "ApplicationCandidateRead",
        "TimelineCandidateRead",
        "StatusChangeIn",
        "ApplicationAdminListItem",
        "ApplicationAdminDetail",
        "AdminApplicationPage",
        "TimelineAdminRead",
        "ReferralCountsIn",
        "ReferralCountsRead",
        "AppliedJobsIn",
        "AppliedJobsRead",
        "ApplicationAttentionItem",
        "ApplicationStatusCounts",
        "JobApplicationCountsIn",
        "JobApplicationCountsRead",
        "CandidateActivityIn",
        "CandidateActivityRead",
        "ErrorResponse",
    } <= components
    candidate_read = schema["components"]["schemas"]["ApplicationCandidateRead"]["properties"]
    assert "candidate_account_id" not in candidate_read and "needs_attention" not in candidate_read
    paths = schema["paths"]
    assert set(paths) == {
        "/health/live",
        "/health/ready",
        "/candidate/applications",
        "/candidate/applications/by-job/{job_id}",
        "/candidate/applications/{application_id}",
        "/candidate/applications/{application_id}/status",
        "/candidate/applications/{application_id}/history",
        "/admin/applications",
        "/admin/applications/{application_id}",
        "/admin/applications/{application_id}/override",
        "/admin/dashboard/attention/applications",
        "/admin/dashboard/analytics/applications",
        "/internal/v1/referral-counts",
        "/internal/v1/applied-jobs",
        "/internal/v1/job-application-counts",
        "/internal/v1/candidate-activity",
        # referral-requests
        "/candidate/referral-requests",
        "/candidate/referral-requests/by-job/{job_id}",
        "/candidate/referral-requests/{request_id}",
        "/candidate/referral-requests/{request_id}/history",
        "/admin/referral-requests",
        "/admin/referral-requests/{request_id}",
        "/admin/referral-requests/{request_id}/forward",
        "/admin/referral-requests/{request_id}/decline",
        "/referrer/referral-requests",
        "/referrer/referral-requests/{request_id}",
        "/referrer/referral-requests/{request_id}/respond",
    }
    apply_responses = paths["/candidate/applications"]["post"]["responses"]
    assert {"200", "201", "401", "403", "404", "409", "422", "503"} <= set(apply_responses)


def test_operations_are_unique_and_by_job_precedes_the_id_route() -> None:
    paths = create_app().openapi()["paths"]
    operation_ids = [
        operation["operationId"] for item in paths.values() for operation in item.values()
    ]
    assert len(operation_ids) == len(set(operation_ids)), "duplicate route"
    ordered = list(paths)
    assert ordered.index("/candidate/applications/by-job/{job_id}") < ordered.index(
        "/candidate/applications/{application_id}"
    )


# --- approval gate on apply (public-job-board-cv-match 9.5, 9.6, 10.3, 15.6) -------


async def _timeline_count(api: Api) -> int:
    async with api.env.sessionmaker() as db:
        return len((await db.scalars(select(ApplicationTimelineEntry))).all())


@pytest.mark.integration
@requires_db
async def test_apply_without_a_session_is_rejected_before_any_lookup(api: Api) -> None:
    job = api.env.jobs.add()
    for headers in ({}, {"Authorization": "Bearer nope"}):
        response = await api.client.post(
            "/candidate/applications", json={"job_id": str(job.id)}, headers=headers
        )
        assert response.status_code == 401
    assert api.env.candidates.lifecycle_calls == []
    assert api.env.jobs.get_job_calls == []
    assert await api.env.rows() == [] and await _timeline_count(api) == 0


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize(
    "lifecycle",
    [
        LifecycleState("Registered"),
        LifecycleState("Under_Review"),
        LifecycleState("One_on_One_Scheduled"),
        LifecycleState("Placed"),
        LifecycleState("Declined"),
        NoRecord(),
    ],
    ids=lambda v: getattr(v, "value", "no_record"),
)
async def test_unapproved_or_missing_candidate_cannot_apply_and_nothing_changes(
    api: Api, lifecycle: LifecycleState | NoRecord
) -> None:
    owner = api.sign_in(Role.CANDIDATE)
    existing = await api.env.new_application(api.session(owner), S.SUBMITTED)
    before = await api.env.row(existing)
    rows_before = len(await api.env.rows())
    timeline_before = await _timeline_count(api)

    api.env.candidates.lifecycle = lifecycle
    response = await api.client.post(
        "/candidate/applications", json={"job_id": str(api.env.jobs.add().id)}, headers=owner
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "apply_not_available"
    assert len(await api.env.rows()) == rows_before
    assert await _timeline_count(api) == timeline_before
    after = await api.env.row(existing)
    assert (after.status, after.status_changed_at) == (before.status, before.status_changed_at)


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize("band", ["Recommended_70_plus", "Possible_fit_50_69", "Stretch_under_50"])
async def test_approved_candidate_is_not_blocked_at_any_match_band(api: Api, band: str) -> None:
    """The apply contract carries no score, so no band can gate it (15.6): the body
    refuses a score field, and the only candidate-service call is the lifecycle read."""
    headers = api.sign_in(Role.CANDIDATE)
    job = api.env.jobs.add(title=band)

    scored = await api.client.post(
        "/candidate/applications",
        json={"job_id": str(job.id), "match_score": 10},
        headers=headers,
    )
    assert scored.status_code == 422
    assert await api.env.rows() == []

    response = await api.client.post(
        "/candidate/applications", json={"job_id": str(job.id)}, headers=headers
    )
    assert response.status_code == 201, response.text
    assert response.json()["application"]["status"] == "Interested"
    assert api.env.candidates.lookup_calls == [] and api.env.candidates.summary_calls == []
