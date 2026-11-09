"""The /internal/matching/* contract over the ASGI app with a faked export service.

Runs without a database: the service behind the router is replaced through the
dependency, so these tests pin the HTTP contract (key guard, shapes, status codes,
idempotent 204) that ai-matching-service's clients are written against.
"""

import os
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_matching_export_service
from app.core.config import get_settings
from app.main import create_app
from app.models.enums import LifecycleState
from app.services.errors import NotFound
from app.services.matching_export import (
    AiUsableNote,
    AiUsableNotes,
    EligibleProfile,
    EligibleProfileFields,
    EligibleProfilePage,
    OverrideEvent,
)

KEY = {"X-Internal-Key": "dev-internal-key"}
NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)
RECORD_ID = uuid.UUID(int=7)


def _profile(record_id: uuid.UUID = RECORD_ID, *, confirmed: bool = True) -> EligibleProfile:
    return EligibleProfile(
        record_id=record_id,
        account_identifier="acc-123",
        lifecycle_state=LifecycleState.APPROVED_ACTIVE,
        facts_version_id=uuid.UUID(int=9) if confirmed else None,
        profile=EligibleProfileFields(
            full_name="Dana",
            location="Haifa",
            years_experience=2,
            desired_title=None,
            key_skills=["python"],
            preferred_languages=["ar", "he"],
            summary=None,
        ),
        facts={"skill_1": "Kubernetes"} if confirmed else None,
        updated_at=NOW,
    )


class FakeExport:
    def __init__(self) -> None:
        self.profiles: dict[uuid.UUID, EligibleProfile] = {RECORD_ID: _profile()}
        self.list_calls: list[dict[str, Any]] = []
        self.events: list[OverrideEvent] = []
        self.notes = AiUsableNotes(record_id=RECORD_ID)

    async def list_eligible(
        self, *, since: datetime | None, cursor: str | None, limit: int
    ) -> EligibleProfilePage:
        self.list_calls.append({"since": since, "cursor": cursor, "limit": limit})
        return EligibleProfilePage(items=list(self.profiles.values()), next_cursor="next-1")

    async def get_eligible(self, *, record_id: uuid.UUID) -> EligibleProfile | None:
        return self.profiles.get(record_id)

    async def ai_usable_notes(self, *, record_id: uuid.UUID) -> AiUsableNotes:
        return AiUsableNotes(
            record_id=record_id, notes=self.notes.notes, fingerprint=self.notes.fingerprint
        )

    async def append_override_event(self, *, event: OverrideEvent) -> None:
        if event.record_id not in self.profiles:
            raise NotFound()
        if any(e.idempotency_key == event.idempotency_key for e in self.events):
            return
        self.events.append(event)


class Harness:
    def __init__(self, app: FastAPI, client: AsyncClient) -> None:
        self.app = app
        self.client = client
        self.export = FakeExport()
        app.dependency_overrides[get_matching_export_service] = lambda: self.export


@pytest.fixture
async def harness(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Harness]:
    # Other test modules clear the settings cache; rebuild Settings from a known
    # env so the app constructs without a database and with the documented key.
    monkeypatch.setenv(
        "DATABASE_URL",
        os.environ.get("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"),
    )
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", "dev-internal-key")
    get_settings.cache_clear()
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Harness(app, client)
    get_settings.cache_clear()


def _event(key: str = "override-1", **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "record_id": str(RECORD_ID),
        "event_type": "match_override_recommended",
        "actor_id": "acc-admin",
        "detail": {
            "job_id": str(uuid.uuid4()),
            "job_title": "Backend",
            "score": 61,
            "band": "Possible_Fit",
        },
        "idempotency_key": key,
    }
    body.update(overrides)
    return body


# --- key guard -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/internal/matching/profiles", None),
        ("GET", f"/internal/matching/profiles/{RECORD_ID}", None),
        ("GET", f"/internal/matching/notes?record_id={RECORD_ID}", None),
        ("POST", "/internal/matching/timeline-events", _event()),
    ],
)
async def test_missing_or_wrong_key_is_401_and_runs_nothing(
    harness: Harness, method: str, path: str, body: dict[str, Any] | None
) -> None:
    for headers in ({}, {"X-Internal-Key": "wrong"}):
        response = await harness.client.request(method, path, json=body, headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"
    assert harness.export.list_calls == [] and harness.export.events == []


# --- C1 -----------------------------------------------------------------------


async def test_list_profiles_returns_the_page_without_contact_fields(harness: Harness) -> None:
    response = await harness.client.get("/internal/matching/profiles", headers=KEY)

    assert response.status_code == 200
    page = response.json()
    assert page["next_cursor"] == "next-1"
    [item] = page["items"]
    assert item["record_id"] == str(RECORD_ID)
    assert item["lifecycle_state"] == "Approved_Active"
    assert item["facts_version_id"] == str(uuid.UUID(int=9))
    assert item["facts"] == {"skill_1": "Kubernetes"}
    assert item["profile"] == {
        "full_name": "Dana",
        "location": "Haifa",
        "years_experience": 2,
        "desired_title": None,
        "key_skills": ["python"],
        "preferred_languages": ["ar", "he"],
        "summary": None,
    }
    assert "contact_email" not in response.text and "phone_number" not in response.text
    [call] = harness.export.list_calls
    assert call == {"since": None, "cursor": None, "limit": 100}


async def test_list_profiles_passes_since_cursor_and_limit(harness: Harness) -> None:
    response = await harness.client.get(
        "/internal/matching/profiles",
        params={"since": "2026-11-01T00:00:00Z", "cursor": "abc", "limit": 200},
        headers=KEY,
    )

    assert response.status_code == 200
    [call] = harness.export.list_calls
    assert call["since"] == datetime(2026, 11, 1, tzinfo=UTC)
    assert call["cursor"] == "abc" and call["limit"] == 200


@pytest.mark.parametrize("limit", ["0", "201", "many"])
async def test_limit_outside_the_contract_is_422(harness: Harness, limit: str) -> None:
    response = await harness.client.get(
        "/internal/matching/profiles", params={"limit": limit}, headers=KEY
    )

    assert response.status_code == 422
    assert response.json()["error"]["field"] == "limit"
    assert harness.export.list_calls == []


async def test_unconfirmed_profile_has_null_facts(harness: Harness) -> None:
    harness.export.profiles[RECORD_ID] = _profile(confirmed=False)

    response = await harness.client.get(f"/internal/matching/profiles/{RECORD_ID}", headers=KEY)

    assert response.status_code == 200
    assert response.json()["facts_version_id"] is None
    assert response.json()["facts"] is None


async def test_unknown_profile_is_404(harness: Harness) -> None:
    response = await harness.client.get(f"/internal/matching/profiles/{uuid.uuid4()}", headers=KEY)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# --- C2 -----------------------------------------------------------------------


async def test_notes_default_to_empty_with_fingerprint_none(harness: Harness) -> None:
    response = await harness.client.get(
        "/internal/matching/notes", params={"record_id": str(RECORD_ID)}, headers=KEY
    )

    assert response.status_code == 200
    assert response.json() == {"record_id": str(RECORD_ID), "notes": [], "fingerprint": "none"}


async def test_notes_shape_carries_only_id_text_and_timestamp(harness: Harness) -> None:
    note = AiUsableNote(note_id=uuid.UUID(int=3), text="Strong in Go.", updated_at=NOW)
    harness.export.notes = AiUsableNotes(record_id=RECORD_ID, notes=(note,), fingerprint="f" * 64)

    response = await harness.client.get(
        "/internal/matching/notes", params={"record_id": str(RECORD_ID)}, headers=KEY
    )

    assert response.status_code == 200
    body = response.json()
    assert body["fingerprint"] == "f" * 64
    assert body["notes"] == [
        {
            "note_id": str(uuid.UUID(int=3)),
            "text": "Strong in Go.",
            "updated_at": "2026-11-09T12:00:00Z",
        }
    ]


async def test_notes_require_a_record_id(harness: Harness) -> None:
    response = await harness.client.get("/internal/matching/notes", headers=KEY)

    assert response.status_code == 422


# --- C6 -----------------------------------------------------------------------


async def test_timeline_event_is_204_and_idempotent(harness: Harness) -> None:
    first = await harness.client.post(
        "/internal/matching/timeline-events", json=_event(), headers=KEY
    )
    second = await harness.client.post(
        "/internal/matching/timeline-events", json=_event(), headers=KEY
    )

    assert first.status_code == 204 and first.content == b""
    assert second.status_code == 204
    [event] = harness.export.events
    assert event.record_id == RECORD_ID and event.actor_id == "acc-admin"
    assert event.idempotency_key == "override-1"
    assert event.detail["score"] == 61 and event.detail["band"] == "Possible_Fit"


async def test_timeline_event_accepts_only_the_override_type(harness: Harness) -> None:
    response = await harness.client.post(
        "/internal/matching/timeline-events", json=_event(event_type="approved"), headers=KEY
    )

    assert response.status_code == 422
    assert response.json()["error"]["field"] == "event_type"
    assert harness.export.events == []


@pytest.mark.parametrize("missing", ["record_id", "actor_id", "detail", "idempotency_key"])
async def test_timeline_event_requires_every_field(harness: Harness, missing: str) -> None:
    body = _event()
    del body[missing]

    response = await harness.client.post(
        "/internal/matching/timeline-events", json=body, headers=KEY
    )

    assert response.status_code == 422
    assert response.json()["error"]["field"] == missing


async def test_timeline_event_for_unknown_record_is_404(harness: Harness) -> None:
    response = await harness.client.post(
        "/internal/matching/timeline-events",
        json=_event(record_id=str(uuid.uuid4())),
        headers=KEY,
    )

    assert response.status_code == 404
    assert harness.export.events == []
