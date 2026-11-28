"""Job_Application_Count_Contract v1 and Candidate_Activity_Contract v1
(admin-dashboard-and-analytics 2.2, 2.3, 5.2, 5.3, 7.5, NFR 2.1)."""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from app.models.enums import ApplicationStatus
from app.schemas.dashboard import (
    CandidateActivityIn,
    CandidateActivityRead,
    JobApplicationCountsIn,
    JobApplicationCountsRead,
)
from tests.conftest import Api, requires_db
from tests.fakes import admin, candidate

S = ApplicationStatus
COUNTS = "/internal/v1/job-application-counts"
ACTIVITY = "/internal/v1/candidate-activity"
KEY = {"X-Internal-Api-Key": "local-dev-application-internal-key"}
CONTRACTS = Path(__file__).parents[1] / "contracts"
COUNTS_GOLDEN: dict[str, Any] = json.loads(
    (CONTRACTS / "job_application_counts_v1.json").read_text("utf-8")
)
ACTIVITY_GOLDEN: dict[str, Any] = json.loads(
    (CONTRACTS / "candidate_activity_v1.json").read_text("utf-8")
)


def _calls(api: Api) -> tuple[int, ...]:
    return (
        len(api.env.jobs.get_job_calls),
        len(api.env.jobs.batch_calls),
        len(api.env.candidates.lookup_calls),
        len(api.env.candidates.lifecycle_calls),
        len(api.env.identity.contact_calls),
    )


# --- Job_Application_Count_Contract ------------------------------------------------


@pytest.mark.integration
@requires_db
async def test_counts_exclude_stale_and_count_the_submission_marker(api: Api) -> None:
    job, empty = api.env.jobs.add(), api.env.jobs.add()
    stale = await api.env.new_application(candidate(), S.SUBMITTED, job_id=job.id)
    api.env.clock.advance(days=30)
    await api.env.sweep().run_once()
    assert (await api.env.row(stale)).status is S.STALE
    await api.env.new_application(candidate(), job_id=job.id)  # interested only
    await api.env.new_application(candidate(), S.SUBMITTED, job_id=job.id)  # submitted
    # Submitted then rejected: still submitted (the marker is never cleared).
    await api.env.new_application(candidate(), S.SUBMITTED, S.REJECTED, job_id=job.id)

    response = await api.client.post(
        COUNTS, json={"job_ids": [str(job.id), str(empty.id), str(job.id)]}, headers=KEY
    )

    assert response.status_code == 200
    assert response.json() == {
        "counts": {
            str(job.id): {"interested": 3, "submitted": 2},
            str(empty.id): {"interested": 0, "submitted": 0},
        }
    }


@pytest.mark.integration
@requires_db
async def test_counts_match_the_golden_shape_and_call_nobody(api: Api) -> None:
    busy, quiet = (uuid.UUID(i) for i in COUNTS_GOLDEN["request"]["job_ids"])
    api.env.jobs.add(job_id=busy)
    await api.env.new_application(candidate(), job_id=busy)
    await api.env.new_application(candidate(), S.SUBMITTED, job_id=busy)
    before = _calls(api)

    response = await api.client.post(COUNTS, json=COUNTS_GOLDEN["request"], headers=KEY)

    assert response.status_code == 200
    assert response.json() == COUNTS_GOLDEN["response"]
    assert response.json()["counts"][str(quiet)] == {"interested": 0, "submitted": 0}
    assert _calls(api) == before


# --- Candidate_Activity_Contract ---------------------------------------------------


@pytest.mark.integration
@requires_db
async def test_activity_is_the_newest_candidate_change_only(api: Api) -> None:
    me, quiet, hl_only = candidate(), candidate(), candidate()
    first = await api.env.new_application(me)
    api.env.clock.advance(days=2)
    await api.env.report(me, first, S.SUBMITTED)
    newest = api.env.clock()
    api.env.clock.advance(days=3)
    # An HL override later on is not the candidate's activity.
    await api.env.override(admin(), first, S.INTERVIEWING)
    # An account whose only change after applying is HL's still has its own apply.
    other = await api.env.new_application(hl_only)
    applied_at = api.env.clock()
    api.env.clock.advance(days=1)
    await api.env.override(admin(), other, S.REJECTED)

    response = await api.client.post(
        ACTIVITY,
        json={"account_ids": [str(me.account_id), str(quiet.account_id), str(hl_only.account_id)]},
        headers=KEY,
    )

    assert response.status_code == 200
    body = response.json()["last_activity"]
    assert set(body) == {str(me.account_id), str(hl_only.account_id)}
    assert datetime.fromisoformat(body[str(me.account_id)]) == newest
    assert datetime.fromisoformat(body[str(hl_only.account_id)]) == applied_at


@pytest.mark.integration
@requires_db
async def test_activity_matches_the_golden_shape_and_call_nobody(api: Api) -> None:
    active, absent = (uuid.UUID(i) for i in ACTIVITY_GOLDEN["request"]["account_ids"])
    when = datetime.fromisoformat(ACTIVITY_GOLDEN["response"]["last_activity"][str(active)])
    api.env.clock.now = when
    await api.env.new_application(candidate(active))
    before = _calls(api)

    response = await api.client.post(ACTIVITY, json=ACTIVITY_GOLDEN["request"], headers=KEY)

    assert response.status_code == 200
    body = response.json()["last_activity"]
    assert set(body) == {str(active)} and str(absent) not in body
    assert datetime.fromisoformat(body[str(active)]) == when
    assert _calls(api) == before


# --- shared rules ------------------------------------------------------------------


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize(("url", "field"), [(COUNTS, "job_ids"), (ACTIVITY, "account_ids")])
async def test_validation_bounds(api: Api, url: str, field: str) -> None:
    hundred = [str(uuid.uuid4()) for _ in range(100)]
    assert (await api.client.post(url, json={field: hundred}, headers=KEY)).status_code == 200
    bodies: tuple[dict[str, Any], ...] = (
        {field: [*hundred, str(uuid.uuid4())]},
        {field: []},
        {field: ["not-a-uuid"]},
        {field: hundred[:1], "extra": True},
        {},
    )
    for body in bodies:
        response = await api.client.post(url, json=body, headers=KEY)
        assert response.status_code == 422, body


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize(("url", "field"), [(COUNTS, "job_ids"), (ACTIVITY, "account_ids")])
async def test_wrong_or_missing_key_is_401(api: Api, url: str, field: str) -> None:
    for headers in ({}, {"X-Internal-Api-Key": "nope"}):
        response = await api.client.post(url, json={field: [str(uuid.uuid4())]}, headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"


def test_golden_files_parse_as_the_contract_models() -> None:
    counts_in = JobApplicationCountsIn.model_validate(COUNTS_GOLDEN["request"])
    counts = JobApplicationCountsRead.model_validate(COUNTS_GOLDEN["response"])
    assert set(counts.counts) == set(counts_in.job_ids)
    activity_in = CandidateActivityIn.model_validate(ACTIVITY_GOLDEN["request"])
    activity = CandidateActivityRead.model_validate(ACTIVITY_GOLDEN["response"])
    assert set(activity.last_activity) < set(activity_in.account_ids)
    assert all(when.tzinfo is not None for when in activity.last_activity.values())


def test_the_contracts_are_published_and_versioned_in_openapi() -> None:
    from app.main import create_app

    paths = create_app().openapi()["paths"]
    counts = paths[COUNTS]["post"]["description"]
    activity = paths[ACTIVITY]["post"]["description"]
    assert "Job_Application_Count_Contract v1" in counts and "/internal/v2/" in counts
    assert "Candidate_Activity_Contract v1" in activity and "/internal/v2/" in activity
