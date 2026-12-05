"""Referral_Count_Contract (Requirement 11, 3.9, 13.9)."""

import json
import random
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.models.enums import ApplicationStatus
from app.schemas.contract import ReferralCountsIn, ReferralCountsRead
from app.services.errors import TransitionNotPermitted
from app.services.referral_counts import ReferralCountService
from tests.conftest import Api, Env, requires_db
from tests.fakes import admin, candidate

S = ApplicationStatus
URL = "/internal/v1/referral-counts"
KEY = {"X-Internal-Api-Key": "local-dev-application-internal-key"}
GOLDEN: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "contracts" / "referral_counts_v1.json").read_text("utf-8")
)


async def _counts(env: Env, *job_ids: uuid.UUID) -> dict[uuid.UUID, int]:
    async with env.sessionmaker() as session:
        return await ReferralCountService(session).counts(job_ids)


@pytest.mark.integration
@requires_db
async def test_counts_only_applications_that_reached_submitted(env: Env) -> None:
    job, other, empty = env.jobs.add(), env.jobs.add(), env.jobs.add()
    await env.new_application(candidate(), job_id=job.id)  # Interested: not counted
    await env.new_application(candidate(), S.WITHDRAWN, job_id=job.id)  # never submitted
    await env.new_application(candidate(), S.SUBMITTED, job_id=job.id)
    await env.new_application(candidate(), S.SUBMITTED, S.INTERVIEWING, job_id=job.id)
    await env.new_application(candidate(), S.SUBMITTED, job_id=other.id)
    unknown = uuid.uuid4()

    counts = await _counts(env, job.id, other.id, empty.id, unknown)

    assert counts == {job.id: 2, other.id: 1, empty.id: 0, unknown: 0}


@pytest.mark.integration
@requires_db
async def test_count_survives_every_later_status(env: Env) -> None:
    job = env.jobs.add()
    hl = admin()
    paths: list[tuple[ApplicationStatus, ...]] = [
        (S.SUBMITTED, S.REJECTED),
        (S.SUBMITTED, S.WITHDRAWN),
        (S.SUBMITTED, S.INTERVIEWING),
        (S.SUBMITTED, S.INTERVIEWING, S.OFFER),
        (S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.HIRED),
        (S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.DECLINED_BY_CANDIDATE),
    ]
    for path in paths:
        await env.new_application(candidate(), *path, job_id=job.id)
    stale = await env.new_application(candidate(), S.SUBMITTED, job_id=job.id)
    assert await _counts(env, job.id) == {job.id: 7}

    env.clock.advance(days=30)
    await env.sweep().run_once()
    assert (await env.row(stale)).status is S.STALE
    assert await _counts(env, job.id) == {job.id: 7}

    # Even an override back to Interested keeps the marker.
    await env.override(hl, stale, S.INTERESTED)
    assert await _counts(env, job.id) == {job.id: 7}


@pytest.mark.integration
@requires_db
async def test_admin_jump_past_submitted_counts(env: Env) -> None:
    job = env.jobs.add()
    application_id = await env.new_application(candidate(), job_id=job.id)
    assert await _counts(env, job.id) == {job.id: 0}
    await env.override(admin(), application_id, S.INTERVIEWING)
    assert await _counts(env, job.id) == {job.id: 1}


@pytest.mark.integration
@requires_db
async def test_each_candidate_counts_once_per_job(env: Env) -> None:
    job = env.jobs.add()
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED, job_id=job.id)
    await env.apply(me, job.id)  # the same application again
    env.clock.advance(days=30)
    await env.sweep().run_once()
    await env.report(me, application_id, S.SUBMITTED)  # reactivated: a second Submitted
    assert await _counts(env, job.id) == {job.id: 1}


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize("seed", range(8))
async def test_no_walk_of_transitions_ever_lowers_the_count(env: Env, seed: int) -> None:
    """Monotonicity (11.11): random self-reports, overrides and sweeps on one job."""
    rng = random.Random(seed)
    job = env.jobs.add()
    hl = admin()
    owners = [candidate() for _ in range(4)]
    ids = [await env.new_application(owner, job_id=job.id) for owner in owners]
    last = 0
    for _ in range(40):
        index = rng.randrange(len(ids))
        target = rng.choice([s for s in S if s is not S.STALE])
        move = rng.choice(["self", "override", "sweep"])
        try:
            if move == "self":
                await env.report(owners[index], ids[index], target)
            elif move == "override":
                await env.override(hl, ids[index], target)
            else:
                env.clock.advance(days=rng.choice([1, 8, 15, 31]))
                await env.sweep().run_once()
        except TransitionNotPermitted:
            pass
        count = (await _counts(env, job.id))[job.id]
        assert count >= last
        last = count
    assert last <= len(ids)


# --- the HTTP contract ------------------------------------------------------------


@pytest.mark.integration
@requires_db
async def test_contract_response_matches_the_golden_shape(api: Api) -> None:
    """Provider guard: fails if the real response differs from referral_counts_v1.json."""
    counted, empty = (uuid.UUID(i) for i in GOLDEN["request"]["job_ids"])
    api.env.jobs.add(job_id=counted)
    for _ in range(GOLDEN["response"]["counts"][str(counted)]):
        await api.env.new_application(candidate(), S.SUBMITTED, job_id=counted)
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
    assert response.json()["counts"][str(empty)] == 0
    # Answering makes no outbound call (13.9).
    assert calls_before == (
        len(api.env.jobs.get_job_calls),
        len(api.env.jobs.batch_calls),
        len(api.env.candidates.lookup_calls),
        len(api.env.candidates.lifecycle_calls),
        len(api.env.identity.contact_calls),
    )


def test_golden_file_parses_as_the_contract_models() -> None:
    request = ReferralCountsIn.model_validate(GOLDEN["request"])
    response = ReferralCountsRead.model_validate(GOLDEN["response"])
    assert set(response.counts) == set(request.job_ids)
    assert set(GOLDEN["response"]) == {"counts"}
    assert all(type(v) is int for v in GOLDEN["response"]["counts"].values())


@pytest.mark.integration
@requires_db
async def test_response_carries_integers_only(api: Api) -> None:
    me = candidate()
    job = api.env.jobs.add()
    await api.env.new_application(me, S.SUBMITTED, job_id=job.id)
    response = await api.client.post(URL, json={"job_ids": [str(job.id)]}, headers=KEY)
    assert response.json() == {"counts": {str(job.id): 1}}
    assert str(me.account_id) not in response.text
    assert "Submitted" not in response.text


@pytest.mark.integration
@requires_db
async def test_validation_bounds(api: Api) -> None:
    hundred = [str(uuid.uuid4()) for _ in range(100)]
    ok = await api.client.post(URL, json={"job_ids": hundred}, headers=KEY)
    assert ok.status_code == 200 and len(ok.json()["counts"]) == 100
    bodies: tuple[dict[str, Any], ...] = (
        {"job_ids": [*hundred, str(uuid.uuid4())]},
        {"job_ids": []},
        {"job_ids": ["not-a-uuid"]},
        {"job_ids": hundred[:1], "extra": True},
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
            URL, json={"job_ids": [str(uuid.uuid4())]}, headers=headers
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"


def test_the_contract_is_published_and_versioned_in_openapi() -> None:
    from app.main import create_app

    schema = create_app().openapi()
    operation = schema["paths"]["/internal/v1/referral-counts"]["post"]
    assert "Referral_Count_Contract v1" in operation["description"]
    assert "/internal/v2/referral-counts" in operation["description"]
    assert {"ReferralCountsIn", "ReferralCountsRead"} <= set(schema["components"]["schemas"])
    # No public route exposes a count. (Public referral-*request* routes exist since
    # referral-requests; none of them references the count contract or a count field.)
    for path, item in schema["paths"].items():
        if path.startswith("/internal"):
            continue
        text = json.dumps(item).lower()
        for marker in ("referralcounts", "referral_count", "referral-count"):
            assert marker not in text, path
