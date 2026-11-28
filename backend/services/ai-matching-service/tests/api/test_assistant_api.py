"""The Assistant routes over the real app (ai-help-assistant 1.1, 1.3, 4.1, 4.2).

The gate and the AssistantService are replaced through their dependencies, so no
database is needed; they are tested in tests/services/test_assistant_gate.py and
tests/services/test_assistant_service.py.
"""

import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.assistant import get_assistant_service, get_question_gate
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.assistant.service import Answer, SourceLink
from app.services.errors import (
    AssistantDisabled,
    AssistantUnavailable,
    DailyLimitReachedError,
    QuestionEmptyError,
    QuestionTooLongError,
)
from app.services.session import Session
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


# --- POST /assistant/questions (ai-help-assistant 4.1, 4.2) ---------------------------

QUESTION_MARKER = "QMARK-api-51d2"


class FakeService:
    """Stands in for AssistantService: records calls and answers or refuses as told."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[str, str, str, str]] = []

    async def ask(self, *, session: Session, token: str, question: str, language: str) -> Answer:
        self.calls.append((session.account_identifier, token, question, language))
        if self.error is not None:
            raise self.error
        return Answer(
            text="You are under review.",
            sources=(SourceLink(label_key="assistant.sources.home", path="/home"),),
            grounded=True,
            remaining_today=18,
        )


async def _asking(service: FakeService, gate: FakeGate | None = None) -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.state.identity_client = FakeIdentity()
    app.dependency_overrides[get_assistant_service] = lambda: service
    app.dependency_overrides[get_question_gate] = lambda: gate or FakeGate({})
    app.dependency_overrides[get_settings] = lambda: Settings.model_validate(
        {"database_url": DUMMY_URL}
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_asking_needs_a_signed_in_user() -> None:
    service = FakeService()
    async for client in _asking(service):
        response = await client.post("/assistant/questions", json={"question": "Hi"})
        assert response.status_code == 401
    assert service.calls == []


async def test_a_question_is_answered_with_its_sources() -> None:
    service = FakeService()
    async for client in _asking(service):
        response = await client.post(
            "/assistant/questions",
            json={"question": "What is my status?", "language": "ar"},
            headers=_auth("candidate-token"),
        )

    assert response.status_code == 200
    assert response.json() == {
        "text": "You are under review.",
        "sources": [{"label_key": "assistant.sources.home", "label_args": {}, "path": "/home"}],
        "grounded": True,
        "remaining_today": 18,
    }
    # The Asker's own token is what the sources are called with.
    assert service.calls == [("acc-candidate", "candidate-token", "What is my status?", "ar")]


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (AssistantDisabled(), 404, "assistant_disabled"),
        (QuestionEmptyError(), 422, "question_empty"),
        (QuestionTooLongError(max_chars=500), 422, "question_too_long"),
        (
            DailyLimitReachedError(retry_after=datetime(2026, 11, 26, 22, 0, tzinfo=UTC)),
            429,
            "daily_limit_reached",
        ),
        (AssistantUnavailable(), 503, "assistant_unavailable"),
    ],
)
async def test_refusals_use_the_error_envelope(error: Exception, status: int, code: str) -> None:
    async for client in _asking(FakeService(error)):
        response = await client.post(
            "/assistant/questions",
            json={"question": "What is my status?"},
            headers=_auth("candidate-token"),
        )
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


async def test_the_limit_says_when_to_retry() -> None:
    retry = datetime(2026, 11, 26, 22, 0, tzinfo=UTC)
    async for client in _asking(FakeService(DailyLimitReachedError(retry_after=retry))):
        response = await client.post(
            "/assistant/questions",
            json={"question": "What is my status?"},
            headers=_auth("candidate-token"),
        )
    assert response.json()["error"]["detail"] == {"retry_after": "2026-11-26T22:00:00+00:00"}


async def test_an_unavailable_identity_service_is_a_dependency_error() -> None:
    app = create_app()
    identity = FakeIdentity()
    identity.available = False
    app.state.identity_client = identity
    app.dependency_overrides[get_assistant_service] = lambda: FakeService()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/assistant/questions",
            json={"question": "What is my status?"},
            headers=_auth("candidate-token"),
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"


async def test_a_bad_body_names_the_field_and_never_echoes_the_question(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    service = FakeService()
    async for client in _asking(service):
        response = await client.post(
            "/assistant/questions",
            json={"question": QUESTION_MARKER, "language": "fr"},
            headers=_auth("candidate-token"),
        )
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["field"] == "language"
    assert QUESTION_MARKER not in response.text
    assert QUESTION_MARKER not in caplog.text
    assert service.calls == []


async def test_the_question_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    async for client in _asking(FakeService(AssistantUnavailable())):
        await client.post(
            "/assistant/questions",
            json={"question": f"What is my status {QUESTION_MARKER}?"},
            headers=_auth("candidate-token"),
        )
    assert QUESTION_MARKER not in caplog.text


async def test_the_status_route_never_asks() -> None:
    service = FakeService()
    async for client in _asking(service):
        response = await client.get("/assistant/status", headers=_auth("admin-token"))
    assert response.status_code == 200
    assert service.calls == []
