"""The internal matching contract end to end (matching-and-scoring 1.6).

Real app, real database (rolled back per test), real MatchingExportService; only
ai-matching-service is faked at its HTTP contract. A candidate uploads and
confirms a CV through the public routes, then the three /internal/matching/*
routes are exercised with and without the internal key, and C3 is observed on
the fake peer. Also: confirm keeps succeeding when the C3 call fails.
"""

import os
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session
from app.clients.ai_matching import HttpAiMatchingClient
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import LifecycleState, TimelineEventType
from app.services.object_storage import LocalObjectStore, build_object_store
from app.services.session import Role, Session
from tests.conftest import requires_db
from tests.fakes.cv import PDF_BYTES
from tests.integration.test_cv_flow import FakeAiMatchingPeer
from tests.services.test_cv_service import _settings

pytestmark = [pytest.mark.integration, requires_db]

ME = "/candidates/me/cv"
PROFILES = "/internal/matching/profiles"
EVENTS = "/internal/matching/timeline-events"
KEY = {"X-Internal-Key": "dev-internal-key"}
WRONG_KEY = {"X-Internal-Key": "not-the-key"}
EMAIL = "dana@example.com"
PHONE = "+972500000000"


@pytest.fixture(autouse=True)
def _known_internal_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("DATABASE_URL", os.environ["DATABASE_URL"])
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", "dev-internal-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class Flow:
    def __init__(
        self, app: FastAPI, client: AsyncClient, db: AsyncSession, peer: FakeAiMatchingPeer
    ) -> None:
        self.app = app
        self.client = client
        self.db = db
        self.peer = peer

    async def seed(self, *, current: bool = True) -> CandidateRecord:
        record = CandidateRecord(
            id=uuid.uuid4(),
            account_identifier=f"acct-{uuid.uuid4()}",
            is_current=current,
            full_name="Dana",
            contact_email=EMAIL,
            phone_number=PHONE,
            location="Haifa",
            years_experience=3,
            key_skills=["python"],
            lifecycle_state=LifecycleState.APPROVED_ACTIVE,
        )
        self.db.add(record)
        await self.db.commit()
        return record

    def act_as(self, record: CandidateRecord) -> None:
        session = Session(record.account_identifier, Role.CANDIDATE)
        self.app.dependency_overrides[get_current_session] = lambda: session

    async def upload_and_parse(self, record: CandidateRecord) -> str:
        """Upload a CV as the record's candidate and let the peer report Parsed."""
        self.act_as(record)
        uploaded = await self.client.post(
            ME, files={"file": ("cv.pdf", PDF_BYTES, "application/pdf")}
        )
        assert uploaded.status_code == 201
        await self.peer.process(self.client, PDF_BYTES, "Parsed")
        return str(uploaded.json()["id"])

    async def confirm(self, record: CandidateRecord, version_id: str) -> httpx.Response:
        self.act_as(record)
        return await self.client.post(
            f"{ME}/versions/{version_id}/confirm", json={"corrections": {}}
        )

    async def admin_timeline(self, record_id: uuid.UUID) -> list[CandidateTimelineEntry]:
        result = await self.db.scalars(
            select(CandidateTimelineEntry)
            .where(CandidateTimelineEntry.record_id == record_id)
            .order_by(CandidateTimelineEntry.seq)
        )
        return list(result.all())


@pytest.fixture
async def flow(db_session: AsyncSession, tmp_path: Path) -> AsyncIterator[Flow]:
    peer = FakeAiMatchingPeer()
    app = create_app()
    store = build_object_store(_settings(object_store_location=str(tmp_path)))
    assert isinstance(store, LocalObjectStore)
    app.state.object_store = store
    app.state.ai_matching_client = HttpAiMatchingClient(
        base_url="http://ai-matching.internal",
        timeout_seconds=5,
        internal_key="dev-internal-key",
        transport=httpx.MockTransport(peer.handle),
    )
    app.dependency_overrides[get_session] = lambda: db_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Flow(app, client, db_session, peer)


def _event(record_id: uuid.UUID, key: str = "override-1") -> dict[str, object]:
    return {
        "record_id": str(record_id),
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


# --- key guard on all three routes ---------------------------------------------


async def test_every_internal_route_refuses_a_missing_or_wrong_key(flow: Flow) -> None:
    record = await flow.seed()
    calls = [
        ("GET", PROFILES, None),
        ("GET", f"{PROFILES}/{record.id}", None),
        ("POST", EVENTS, _event(record.id)),
    ]
    for method, path, body in calls:
        for headers in ({}, WRONG_KEY):
            response = await flow.client.request(method, path, json=body, headers=headers)
            assert response.status_code == 401, (method, path, headers)
            assert response.json()["error"]["code"] == "unauthenticated"
    # The refused POSTs wrote nothing.
    assert await flow.admin_timeline(record.id) == []


# --- C1 -----------------------------------------------------------------------


async def test_profiles_export_confirmed_facts_without_contacts_and_skip_unconfirmed(
    flow: Flow,
) -> None:
    confirmed = await flow.seed()
    parsed_only = await flow.seed()
    not_current = await flow.seed(current=False)
    version_id = await flow.upload_and_parse(confirmed)
    assert (await flow.confirm(confirmed, version_id)).status_code == 200
    await flow.upload_and_parse(parsed_only)

    listing = await flow.client.get(PROFILES, params={"limit": 200}, headers=KEY)
    assert listing.status_code == 200
    by_id = {item["record_id"]: item for item in listing.json()["items"]}

    assert str(not_current.id) not in by_id
    item = by_id[str(confirmed.id)]
    assert item["facts_version_id"] == version_id
    # The confirmed facts hold the CV's email too; the export leaves it out.
    assert item["facts"] == {"skill_1": "Python"}
    assert "@" not in listing.text and f"dana+{version_id[:4]}" not in listing.text
    assert item["lifecycle_state"] == "Approved_Active"
    assert item["profile"]["full_name"] == "Dana" and item["profile"]["key_skills"] == ["python"]
    # A parsed-but-unconfirmed CV never reaches matching (5.9, PRD A1).
    unconfirmed = by_id[str(parsed_only.id)]
    assert unconfirmed["facts_version_id"] is None and unconfirmed["facts"] is None
    # No contact field, storage reference or internal address anywhere (NFR 1.3).
    assert EMAIL not in listing.text and PHONE not in listing.text
    assert "contact_email" not in listing.text and "phone_number" not in listing.text
    assert "local://" not in listing.text and "ai-matching.internal" not in listing.text

    single = await flow.client.get(f"{PROFILES}/{confirmed.id}", headers=KEY)
    assert single.status_code == 200 and single.json() == item
    assert (await flow.client.get(f"{PROFILES}/{not_current.id}", headers=KEY)).status_code == 404
    assert (await flow.client.get(f"{PROFILES}/{uuid.uuid4()}", headers=KEY)).status_code == 404


async def test_erased_record_is_not_exported_and_takes_no_override_event(flow: Flow) -> None:
    record = await flow.seed()
    # Read the id now: a rollback inside the service expires the instance.
    record_id = record.id
    record.erased_at = record.updated_at
    await flow.db.commit()

    single = await flow.client.get(f"{PROFILES}/{record_id}", headers=KEY)
    listing = await flow.client.get(PROFILES, params={"limit": 200}, headers=KEY)
    event = await flow.client.post(EVENTS, json=_event(record_id), headers=KEY)

    assert single.status_code == 404
    assert str(record_id) not in {item["record_id"] for item in listing.json()["items"]}
    assert event.status_code == 404
    assert await flow.admin_timeline(record_id) == []


async def test_profiles_page_with_cursor_covers_every_current_record_once(flow: Flow) -> None:
    records = [await flow.seed() for _ in range(3)]
    expected = {str(r.id) for r in records}

    seen: list[str] = []
    cursor: str | None = None
    for _ in range(100):
        params: dict[str, str | int] = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        page = await flow.client.get(PROFILES, params=params, headers=KEY)
        assert page.status_code == 200
        seen.extend(item["record_id"] for item in page.json()["items"])
        cursor = page.json()["next_cursor"]
        if cursor is None:
            break
    else:
        pytest.fail("pagination never terminated")

    assert expected <= set(seen) and len(seen) == len(set(seen))
    assert (
        await flow.client.get(PROFILES, params={"cursor": "bad"}, headers=KEY)
    ).status_code == 422


async def test_profiles_since_includes_a_record_confirmed_after_it(flow: Flow) -> None:
    record = await flow.seed()
    before = await flow.client.get(f"{PROFILES}/{record.id}", headers=KEY)
    since = before.json()["updated_at"]

    version_id = await flow.upload_and_parse(record)
    assert (await flow.confirm(record, version_id)).status_code == 200

    page = await flow.client.get(PROFILES, params={"since": since, "limit": 200}, headers=KEY)
    assert page.status_code == 200
    [item] = [i for i in page.json()["items"] if i["record_id"] == str(record.id)]
    assert item["facts_version_id"] == version_id
    assert item["updated_at"] >= since


# --- C6 -----------------------------------------------------------------------


async def test_override_event_lands_once_on_the_admin_timeline(flow: Flow) -> None:
    record = await flow.seed()
    # Read the id now: a rollback inside the service expires the instance.
    record_id = record.id

    first = await flow.client.post(EVENTS, json=_event(record_id), headers=KEY)
    repeat = await flow.client.post(EVENTS, json=_event(record_id), headers=KEY)
    other = await flow.client.post(EVENTS, json=_event(record_id, key="override-2"), headers=KEY)
    unknown = await flow.client.post(EVENTS, json=_event(uuid.uuid4()), headers=KEY)

    assert (first.status_code, repeat.status_code, other.status_code) == (204, 204, 204)
    assert unknown.status_code == 404
    entries = await flow.admin_timeline(record_id)
    assert [e.event_type for e in entries] == [TimelineEventType.MATCH_OVERRIDE_RECOMMENDED] * 2
    assert [e.detail["idempotency_key"] for e in entries if e.detail] == [
        "override-1",
        "override-2",
    ]
    assert all(e.actor_id == "acc-admin" and e.from_state is None for e in entries)


async def test_override_event_never_reaches_the_candidate(flow: Flow) -> None:
    record = await flow.seed()
    assert (await flow.client.post(EVENTS, json=_event(record.id), headers=KEY)).status_code == 204

    flow.act_as(record)
    own = await flow.client.get("/candidates/me")

    assert own.status_code == 200
    assert "match_override_recommended" not in own.text
    assert "override-1" not in own.text


# --- C3 -----------------------------------------------------------------------


async def test_confirm_notifies_matching_and_survives_a_failed_notification(flow: Flow) -> None:
    record = await flow.seed()
    version_id = await flow.upload_and_parse(record)

    confirmed = await flow.confirm(record, version_id)

    assert confirmed.status_code == 200 and confirmed.json()["parse_status"] == "Confirmed"
    [event] = flow.peer.profile_events
    assert event["record_id"] == str(record.id) and event["facts_version_id"] == version_id
    assert "occurred_at" in event

    flow.peer.accepts_profile_events = False
    second = await flow.seed()
    second_version = await flow.upload_and_parse(second)

    confirmed = await flow.confirm(second, second_version)

    assert confirmed.status_code == 200 and confirmed.json()["parse_status"] == "Confirmed"
    assert len(flow.peer.profile_events) == 1
    exported = await flow.client.get(f"{PROFILES}/{second.id}", headers=KEY)
    assert exported.json()["facts_version_id"] == second_version
