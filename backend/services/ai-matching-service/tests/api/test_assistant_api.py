"""The Assistant status route over the real app (ai-help-assistant 1.1, 1.3).

The gate is replaced through its dependency, so no database is needed; the gate
itself is tested in tests/services/test_assistant_gate.py.
"""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.assistant import get_question_gate
from app.core.config import Settings, get_settings
from app.main import create_app
from tests.fakes import FakeIdentity

DUMMY_URL = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


class FakeGate:
    def __init__(self, remaining: dict[str, int]) -> None:
        self._remaining = remaining
        self.asked: list[str] = []

    async def remaining(self, *, account_identifier: str) -> int:
        self.asked.append(account_identifier)
        return self._remaining.get(account_identifier, 20)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def gate() -> FakeGate:
    return FakeGate({"acc-candidate": 7})


async def _client(gate: FakeGate, **settings: Any) -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.state.identity_client = FakeIdentity()
    app.dependency_overrides[get_question_gate] = lambda: gate
    app.dependency_overrides[get_settings] = lambda: Settings.model_validate(
        {"database_url": DUMMY_URL, **settings}
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
async def client(gate: FakeGate) -> AsyncIterator[AsyncClient]:
    async for c in _client(gate):
        yield c


async def test_status_needs_a_signed_in_user(client: AsyncClient) -> None:
    assert (await client.get("/assistant/status")).status_code == 401
    assert (await client.get("/assistant/status", headers=_auth("nobody"))).status_code == 401


@pytest.mark.parametrize("token", ["candidate-token", "referrer-token", "admin-token"])
async def test_every_role_gets_the_status(client: AsyncClient, token: str) -> None:
    response = await client.get("/assistant/status", headers=_auth(token))

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"enabled", "daily_limit", "question_max_chars", "remaining_today"}
    assert body["enabled"] is True
    assert body["daily_limit"] == 20
    assert body["question_max_chars"] == 500


async def test_remaining_is_the_callers_own(client: AsyncClient, gate: FakeGate) -> None:
    response = await client.get("/assistant/status", headers=_auth("candidate-token"))

    assert response.json()["remaining_today"] == 7
    assert gate.asked == ["acc-candidate"]


async def test_status_shows_a_switched_off_assistant(gate: FakeGate) -> None:
    async for client in _client(gate, assistant_enabled=False):
        body = (await client.get("/assistant/status", headers=_auth("admin-token"))).json()
        assert body["enabled"] is False


async def test_status_reflects_configured_limits(gate: FakeGate) -> None:
    async for client in _client(gate, assistant_daily_limit=5, assistant_question_max_chars=120):
        body = (await client.get("/assistant/status", headers=_auth("referrer-token"))).json()
        assert (body["daily_limit"], body["question_max_chars"]) == (5, 120)
