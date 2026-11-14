"""Provider side of the own-lifecycle contract job-service consumes (referrers-and-jobs).

job-service calls ``GET /candidates/me`` with the caller's bearer token and reads
only ``lifecycle_state`` to decide Browsing_Eligibility (15.1, 15.3, 17.6). This
pins that a registered Candidate in every lifecycle state gets 200 with a
``lifecycle_state`` from the enum, and a Candidate with no record gets 404.
No production change belongs to this test.
"""

from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session
from app.db.session import get_session
from app.main import create_app
from app.models.enums import LifecycleState
from tests.conftest import requires_db
from tests.factories import candidate, make_record

pytestmark = [pytest.mark.integration, requires_db]


@pytest.fixture
async def api(db_session: AsyncSession) -> AsyncIterator[tuple[AsyncClient, FastAPI]]:
    app = create_app()

    async def session_override() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_session] = session_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, app


@pytest.mark.parametrize("state", list(LifecycleState))
async def test_me_returns_the_lifecycle_state_for_every_state(
    api: tuple[AsyncClient, FastAPI], db_session: AsyncSession, state: LifecycleState
) -> None:
    client, app = api
    account = f"contract-{state.value}"
    await make_record(db_session, account=account, lifecycle_state=state)
    app.dependency_overrides[get_current_session] = lambda: candidate(account)

    response = await client.get("/candidates/me")

    assert response.status_code == 200
    body = response.json()
    assert body["lifecycle_state"] == state.value
    assert body["lifecycle_state"] in {member.value for member in LifecycleState}


async def test_me_is_404_for_a_candidate_without_a_record(
    api: tuple[AsyncClient, FastAPI],
) -> None:
    client, app = api
    app.dependency_overrides[get_current_session] = lambda: candidate("contract-no-record")

    response = await client.get("/candidates/me")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
