"""Applied_Jobs_Contract (job-alerts 1.4, NFR 2.1)."""

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.models.enums import ApplicationStatus
from app.schemas.contract import AppliedJobsIn, AppliedJobsRead
from app.services.applied_jobs import AppliedJobsService
from tests.conftest import Api, Env, requires_db
from tests.fakes import admin, candidate

S = ApplicationStatus
URL = "/internal/v1/applied-jobs"
KEY = {"X-Internal-Api-Key": "local-dev-application-internal-key"}
GOLDEN: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "contracts" / "applied_jobs_v1.json").read_text("utf-8")
)


async def _applied(env: Env, *account_ids: uuid.UUID) -> dict[uuid.UUID, list[uuid.UUID]]:
    async with env.sessionmaker() as session:
        return await AppliedJobsService(session).applied(account_ids)


@pytest.mark.integration
@requires_db
async def test_every_requested_account_is_answered(env: Env) -> None:
    me, other, nobody = candidate(), candidate(), uuid.uuid4()
    first, second = env.jobs.add(), env.jobs.add()
    await env.new_application(me, job_id=first.id)
    await env.new_application(me, S.SUBMITTED, job_id=second.id)
    await env.new_application(other, job_id=second.id)

    applied = await _applied(env, me.account_id, other.account_id, nobody)

    assert applied == {
        me.account_id: sorted([first.id, second.id]),
        other.account_id: [second.id],
        nobody: [],
    }


@pytest.mark.integration
@requires_db
async def test_every_status_counts_stale_and_closed_included(env: Env) -> None:
    me = candidate()
    paths: list[tuple[ApplicationStatus, ...]] = [
        (),
        (S.SUBMITTED, S.INTERVIEWING),
        (S.SUBMITTED, S.REJECTED),
        (S.WITHDRAWN,),
        (S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.HIRED),
        (S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.DECLINED_BY_CANDIDATE),
    ]
    jobs = [env.jobs.add() for _ in paths]
    for job, path in zip(jobs, paths, strict=True):
        await env.new_application(me, *path, job_id=job.id)
    stale_job = env.jobs.add()
    stale = await env.new_application(me, S.SUBMITTED, job_id=stale_job.id)
    env.clock.advance(days=30)
    await env.sweep().run_once()
    assert (await env.row(stale)).status is S.STALE
    # A job closed after the application still counts: the answer reads no job.
    env.jobs.set_open(jobs[0].id, False)

    applied = await _applied(env, me.account_id)

    assert applied == {me.account_id: sorted([*(job.id for job in jobs), stale_job.id])}


@pytest.mark.integration
@requires_db
async def test_an_admin_override_back_to_interested_still_counts(env: Env) -> None:
    me = candidate()
    job = env.jobs.add()
    application_id = await env.new_application(me, S.SUBMITTED, job_id=job.id)
    await env.override(admin(), application_id, S.INTERESTED)
    assert await _applied(env, me.account_id) == {me.account_id: [job.id]}


@pytest.mark.integration
@requires_db
async def test_repeated_ids_are_answered_once(env: Env) -> None:
    me = candidate()
    job = env.jobs.add()
    await env.new_application(me, job_id=job.id)
    assert await _applied(env, me.account_id, me.account_id) == {me.account_id: [job.id]}


# --- the HTTP contract ------------------------------------------------------------


@pytest.mark.integration
@requires_db
async def test_contract_response_matches_the_golden_shape(api: Api) -> None:
    """Provider guard: fails if the real response differs from applied_jobs_v1.json."""
    with_jobs, without = (uuid.UUID(i) for i in GOLDEN["request"]["account_ids"])
    me = candidate(with_jobs)
    for job_id in GOLDEN["response"]["applied"][str(with_jobs)]:
        api.env.jobs.add(job_id=uuid.UUID(job_id))
        await api.env.new_application(me, job_id=uuid.UUID(job_id))
    calls_before = (
        len(api.env.jobs.get_job_calls),
        len(api.env.jobs.batch_calls),
        len(api.env.candidates.lookup_calls),
        len(api.env.candidates.lifecycle_calls),
        len(api.env.identity.contact_calls),
    )

    response = await api.client.post(URL, json=GOLDEN["request"], headers=KEY)

    assert response.status_code == 200
    assert response.json() == GOLDEN["response"]
    assert response.json()["applied"][str(without)] == []
    # Answering makes no outbound call.
    assert calls_before == (
        len(api.env.jobs.get_job_calls),
        len(api.env.jobs.batch_calls),
        len(api.env.candidates.lookup_calls),
        len(api.env.candidates.lifecycle_calls),
        len(api.env.identity.contact_calls),
    )


def test_golden_file_parses_as_the_contract_models() -> None:
    request = AppliedJobsIn.model_validate(GOLDEN["request"])
    response = AppliedJobsRead.model_validate(GOLDEN["response"])
    assert set(response.applied) == set(request.account_ids)
    assert set(GOLDEN["response"]) == {"applied"}


@pytest.mark.integration
@requires_db
async def test_response_carries_identifiers_only(api: Api) -> None:
    me = candidate()
    job = api.env.jobs.add()
    await api.env.new_application(me, S.SUBMITTED, job_id=job.id)
    response = await api.client.post(URL, json={"account_ids": [str(me.account_id)]}, headers=KEY)
    assert response.json() == {"applied": {str(me.account_id): [str(job.id)]}}
    assert "Submitted" not in response.text and "Acme" not in response.text


@pytest.mark.integration
@requires_db
async def test_validation_bounds(api: Api) -> None:
    hundred = [str(uuid.uuid4()) for _ in range(100)]
    ok = await api.client.post(URL, json={"account_ids": hundred}, headers=KEY)
    assert ok.status_code == 200 and len(ok.json()["applied"]) == 100
    assert all(jobs == [] for jobs in ok.json()["applied"].values())
    bodies: tuple[dict[str, Any], ...] = (
        {"account_ids": [*hundred, str(uuid.uuid4())]},
        {"account_ids": []},
        {"account_ids": ["not-a-uuid"]},
        {"account_ids": hundred[:1], "extra": True},
        {},
    )
    for body in bodies:
        response = await api.client.post(URL, json=body, headers=KEY)
        assert response.status_code == 422, body
        assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.integration
@requires_db
async def test_wrong_key_is_401(api: Api) -> None:
    for headers in ({}, {"X-Internal-Api-Key": "nope"}):
        response = await api.client.post(
            URL, json={"account_ids": [str(uuid.uuid4())]}, headers=headers
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"


def test_the_contract_is_published_and_versioned_in_openapi() -> None:
    from app.main import create_app

    schema = create_app().openapi()
    operation = schema["paths"]["/internal/v1/applied-jobs"]["post"]
    assert "Applied_Jobs_Contract v1" in operation["description"]
    assert "/internal/v2/applied-jobs" in operation["description"]
    assert {"AppliedJobsIn", "AppliedJobsRead"} <= set(schema["components"]["schemas"])
