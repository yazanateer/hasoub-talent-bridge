"""Peer failures: Apply fails closed, reads degrade (1.9, 7.4, 13.6-13.8)."""

import httpx
import pytest

from app.clients.candidate import Unavailable
from app.clients.job import HttpJobClient
from app.models.enums import ApplicationStatus
from app.services.applications import AdminFilters, ApplicationService
from app.services.errors import DependencyUnavailable
from tests.conftest import Api, Env, requires_db
from tests.fakes import admin, candidate

pytestmark = [pytest.mark.integration, requires_db]


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


@pytest.mark.parametrize(
    "handler",
    [
        _timeout,
        lambda _: httpx.Response(500),
        lambda _: httpx.Response(200, json={"malformed": True}),
        lambda _: httpx.Response(401, json={"error": {"code": "unauthenticated"}}),
    ],
    ids=["timeout", "5xx", "malformed", "peer-401"],
)
async def test_job_service_failure_on_apply_is_503_and_writes_no_row(env: Env, handler) -> None:  # type: ignore[no-untyped-def]
    real_client = HttpJobClient(
        base_url="http://job.internal:8003",
        timeout_seconds=1,
        internal_api_key="k",
        transport=httpx.MockTransport(handler),
    )
    job = env.jobs.add()
    async with env.sessionmaker() as db:
        service = ApplicationService(db, real_client, env.candidates, env.clock, env.queue.enqueue)
        with pytest.raises(DependencyUnavailable) as exc_info:
            await service.apply(candidate(), "tok", job.id)
    await real_client.aclose()
    assert "job.internal" not in exc_info.value.message
    assert await env.rows() == []
    # Fail closed: the candidate check was never reached.
    assert env.candidates.lifecycle_calls == []


async def test_candidate_service_failure_on_apply_is_503_and_writes_no_row(env: Env) -> None:
    env.candidates.lifecycle = Unavailable()
    with pytest.raises(DependencyUnavailable):
        await env.apply(candidate(), env.jobs.add().id)
    assert await env.rows() == []


async def test_job_service_failure_on_list_degrades_instead_of_failing(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, ApplicationStatus.SUBMITTED)
    env.jobs.unavailable = True

    page = await env.call(lambda s: s.list_own(me, None, 20))
    (item,) = page.items
    assert item.id == application_id
    assert item.job is None and item.job_details_available is False

    one = await env.call(lambda s: s.get_own(me, application_id))
    assert one.job is None and one.job_details_available is False

    admin_page = await env.call(lambda s: s.list_admin(admin(), AdminFilters(), None, 20))
    assert admin_page.items[0].job is None
    assert admin_page.items[0].job_details_available is False


async def test_a_job_missing_from_the_batch_degrades_that_row_only(env: Env) -> None:
    me = candidate()
    kept = await env.new_application(me)
    env.clock.advance(minutes=1)
    gone = await env.new_application(me)
    del env.jobs.jobs[(await env.row(gone)).job_id]

    page = await env.call(lambda s: s.list_own(me, None, 20))
    by_id = {item.id: item for item in page.items}
    assert by_id[gone].job is None and by_id[gone].job_details_available is False
    assert by_id[kept].job is not None and by_id[kept].job_details_available is True


async def test_self_report_still_works_while_the_job_service_is_down(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me)
    env.jobs.unavailable = True
    result = await env.report(me, application_id, ApplicationStatus.SUBMITTED)
    assert result.status is ApplicationStatus.SUBMITTED
    assert result.job_details_available is False


async def test_identity_failure_is_503_over_the_api(api: Api) -> None:
    from app.clients.identity import IdentityUnavailableError

    api.env.identity.sessions["down"] = IdentityUnavailableError("down")
    response = await api.client.get(
        "/candidate/applications", headers={"Authorization": "Bearer down"}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"


async def test_job_failure_on_apply_is_503_over_the_api(api: Api) -> None:
    headers = api.sign_in(candidate().role)
    job = api.env.jobs.add()
    api.env.jobs.unavailable = True
    response = await api.client.post(
        "/candidate/applications", json={"job_id": str(job.id)}, headers=headers
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"
    assert await api.env.rows() == []
