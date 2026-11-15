"""The /internal/v1/applications/* contracts over the ASGI app.

The key guard, validation and the golden contract shapes run without a database
(the services behind the router are faked); the end-to-end cases at the bottom
use the real services and database. The golden files are the same JSON
application-service uses as its client mock bodies (applications-external-flow
10.9, 13.11, 13.13).
"""

import json
import os
import uuid
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_candidate_lookup_service, get_placement_integration_service
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import LifecycleState, TimelineEventType
from app.schemas.application_integration import (
    CandidateLookupIn,
    CandidateLookupOut,
    PlacementConflictOut,
    PlacementIn,
    PlacementOut,
)
from app.services.application_integration import (
    CandidateSummary,
    LookupResult,
    PlacementCommand,
    PlacementNotPossible,
    PlacementResult,
)
from app.services.errors import NotFound
from tests.conftest import requires_db
from tests.factories import make_record

KEY = {"X-Internal-Key": "dev-internal-key"}
LOOKUP_URL = "/internal/v1/applications/candidates/lookup"
PLACEMENT_URL = "/internal/v1/applications/placements"
CONTRACTS = Path(__file__).parents[1] / "contracts"
LOOKUP: dict[str, Any] = json.loads((CONTRACTS / "applications_lookup_v1.json").read_text("utf-8"))
PLACEMENT: dict[str, Any] = json.loads(
    (CONTRACTS / "applications_placement_v1.json").read_text("utf-8")
)


class FakeLookup:
    def __init__(self) -> None:
        self.calls: list[list[uuid.UUID]] = []

    async def lookup(self, account_identifiers: Sequence[uuid.UUID]) -> LookupResult:
        self.calls.append(list(account_identifiers))
        item = LOOKUP["response"]["items"][0]
        known = uuid.UUID(item["account_identifier"])
        return LookupResult(
            items=[
                CandidateSummary(
                    account_identifier=known,
                    record_id=uuid.UUID(item["record_id"]),
                    full_name=item["full_name"],
                    lifecycle_state=LifecycleState(item["lifecycle_state"]),
                )
            ]
            if known in account_identifiers
            else [],
            not_found=[i for i in account_identifiers if i != known],
        )


class FakePlacements:
    def __init__(self) -> None:
        self.calls: list[PlacementCommand] = []
        self.outcome: PlacementResult | Exception = PlacementResult(LifecycleState.PLACED, False)

    async def place(self, command: PlacementCommand) -> PlacementResult:
        self.calls.append(command)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class Harness:
    def __init__(self, app: FastAPI, client: AsyncClient) -> None:
        self.app = app
        self.client = client
        self.lookup = FakeLookup()
        self.placements = FakePlacements()
        app.dependency_overrides[get_candidate_lookup_service] = lambda: self.lookup
        app.dependency_overrides[get_placement_integration_service] = lambda: self.placements


@pytest.fixture
async def app(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FastAPI]:
    # Other test modules clear the settings cache; rebuild Settings from a known
    # env so the app constructs without a database and with the documented key.
    monkeypatch.setenv(
        "DATABASE_URL",
        os.environ.get("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"),
    )
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", "dev-internal-key")
    get_settings.cache_clear()
    yield create_app()
    get_settings.cache_clear()


@pytest.fixture
async def harness(app: FastAPI) -> AsyncIterator[Harness]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Harness(app, client)


# --- key guard -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "body"), [(LOOKUP_URL, LOOKUP["request"]), (PLACEMENT_URL, PLACEMENT["request"])]
)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Internal-Key": ""},
        {"X-Internal-Key": "wrong"},
        {"X-Internal-Api-Key": "dev-internal-key"},
        {"Authorization": "Bearer dev-internal-key"},
    ],
)
async def test_missing_or_wrong_key_is_401_and_runs_nothing(
    harness: Harness, path: str, body: dict[str, Any], headers: dict[str, str]
) -> None:
    response = await harness.client.post(path, json=body, headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
    assert harness.lookup.calls == [] and harness.placements.calls == []


async def test_key_is_checked_before_the_body_is_validated(harness: Harness) -> None:
    for path in (LOOKUP_URL, PLACEMENT_URL):
        response = await harness.client.post(path, json={"nonsense": True})
        assert response.status_code == 401


# --- lookup ---------------------------------------------------------------------


async def test_lookup_matches_the_golden_contract(harness: Harness) -> None:
    """Provider guard: fails if the response differs from applications_lookup_v1.json."""
    response = await harness.client.post(LOOKUP_URL, json=LOOKUP["request"], headers=KEY)
    assert response.status_code == 200
    assert response.json() == LOOKUP["response"]
    assert harness.lookup.calls == [
        [uuid.UUID(i) for i in LOOKUP["request"]["account_identifiers"]]
    ]


def test_lookup_golden_file_is_exactly_the_contract_models() -> None:
    CandidateLookupIn.model_validate(LOOKUP["request"])
    CandidateLookupOut.model_validate(LOOKUP["response"])
    assert set(LOOKUP["response"]) == set(CandidateLookupOut.model_fields)
    assert set(LOOKUP["response"]["items"][0]) == {
        "account_identifier",
        "record_id",
        "full_name",
        "lifecycle_state",
    }


@pytest.mark.parametrize(
    "body",
    [
        {"account_identifiers": []},
        {"account_identifiers": [str(uuid.uuid4()) for _ in range(101)]},
        {"account_identifiers": ["not-a-uuid"]},
        {"account_identifiers": [str(uuid.uuid4())], "include_notes": True},
        {},
    ],
)
async def test_lookup_validation(harness: Harness, body: dict[str, Any]) -> None:
    response = await harness.client.post(LOOKUP_URL, json=body, headers=KEY)
    assert response.status_code == 422
    assert harness.lookup.calls == []


async def test_lookup_accepts_100_identifiers(harness: Harness) -> None:
    body = {"account_identifiers": [str(uuid.uuid4()) for _ in range(100)]}
    response = await harness.client.post(LOOKUP_URL, json=body, headers=KEY)
    assert response.status_code == 200 and len(response.json()["not_found"]) == 100


# --- placement ------------------------------------------------------------------


async def test_placement_matches_the_golden_contract(harness: Harness) -> None:
    """Provider guard: fails if a response differs from applications_placement_v1.json."""
    placed = await harness.client.post(PLACEMENT_URL, json=PLACEMENT["request"], headers=KEY)
    assert placed.status_code == 200 and placed.json() == PLACEMENT["response"]
    (command,) = harness.placements.calls
    request = PLACEMENT["request"]
    assert command == PlacementCommand(
        account_identifier=uuid.UUID(request["account_identifier"]),
        application_id=uuid.UUID(request["application_id"]),
        actor_id=request["actor_id"],
        idempotency_key=request["idempotency_key"],
    )

    harness.placements.outcome = PlacementResult(LifecycleState.PLACED, True)
    again = await harness.client.post(PLACEMENT_URL, json=PLACEMENT["request"], headers=KEY)
    assert again.status_code == 200 and again.json() == PLACEMENT["already_placed_response"]

    harness.placements.outcome = PlacementNotPossible(LifecycleState.UNDER_REVIEW)
    conflict = await harness.client.post(PLACEMENT_URL, json=PLACEMENT["request"], headers=KEY)
    assert conflict.status_code == 409 and conflict.json() == PLACEMENT["conflict_response"]

    harness.placements.outcome = NotFound("No current candidate record exists for this account.")
    missing = await harness.client.post(PLACEMENT_URL, json=PLACEMENT["request"], headers=KEY)
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"


def test_placement_golden_file_is_exactly_the_contract_models() -> None:
    PlacementIn.model_validate(PLACEMENT["request"])
    assert set(PLACEMENT["request"]) == set(PlacementIn.model_fields)
    for key in ("response", "already_placed_response"):
        PlacementOut.model_validate(PLACEMENT[key])
        assert set(PLACEMENT[key]) == {"lifecycle_state", "already_placed"}
    PlacementConflictOut.model_validate(PLACEMENT["conflict_response"])
    assert set(PLACEMENT["conflict_response"]) == {"current_state"}


@pytest.mark.parametrize(
    "change",
    [
        {"account_identifier": "nope"},
        {"application_id": None},
        {"actor_id": ""},
        {"actor_id": "x" * 65},
        {"actor_kind": "Referrer"},
        {"idempotency_key": ""},
        {"lifecycle_state": "Placed"},
    ],
)
async def test_placement_validation(harness: Harness, change: dict[str, Any]) -> None:
    response = await harness.client.post(
        PLACEMENT_URL, json={**PLACEMENT["request"], **change}, headers=KEY
    )
    assert response.status_code == 422
    assert harness.placements.calls == []


@pytest.mark.parametrize("actor", [("system", "System"), (str(uuid.uuid4()), "HL_Admin")])
async def test_placement_accepts_system_and_admin_actors(
    harness: Harness, actor: tuple[str, str]
) -> None:
    body = {**PLACEMENT["request"], "actor_id": actor[0], "actor_kind": actor[1]}
    response = await harness.client.post(PLACEMENT_URL, json=body, headers=KEY)
    assert response.status_code == 200
    assert harness.placements.calls[0].actor_id == actor[0]


# --- OpenAPI ----------------------------------------------------------------------


def test_contracts_are_published_and_versioned_in_openapi(app: FastAPI) -> None:
    schema = app.openapi()
    for path in (LOOKUP_URL, PLACEMENT_URL):
        operation = schema["paths"][path]["post"]
        assert "/internal/v2/applications" in operation["description"]
    assert {
        "CandidateLookupIn",
        "CandidateLookupOut",
        "CandidateLookupItem",
        "PlacementIn",
        "PlacementOut",
        "PlacementConflictOut",
    } <= set(schema["components"]["schemas"])
    placement = schema["paths"][PLACEMENT_URL]["post"]["responses"]
    assert {"200", "401", "404", "409", "422"} <= set(placement)
    # No public route was added for placements or application data.
    for path in schema["paths"]:
        if "applications" in path or "placement" in path:
            assert path.startswith("/internal/"), path


# --- end to end, real services and database ---------------------------------------


@pytest.fixture
async def live(app: FastAPI, db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    async def session() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_session] = session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.mark.integration
@requires_db
async def test_lookup_and_placement_end_to_end(live: AsyncClient, db_session: AsyncSession) -> None:
    account, application_id = uuid.uuid4(), uuid.uuid4()
    record = await make_record(
        db_session, str(account), lifecycle_state=LifecycleState.APPROVED_ACTIVE
    )
    record_id = record.id  # a rollback inside the service expires the instance
    missing = uuid.uuid4()

    lookup = await live.post(
        LOOKUP_URL, json={"account_identifiers": [str(account), str(missing)]}, headers=KEY
    )
    assert lookup.status_code == 200
    assert lookup.json() == {
        "items": [
            {
                "account_identifier": str(account),
                "record_id": str(record_id),
                "full_name": "Dana",
                "lifecycle_state": "Approved_Active",
            }
        ],
        "not_found": [str(missing)],
    }
    assert "dana@example.com" not in lookup.text and "+972" not in lookup.text

    body = {
        "account_identifier": str(account),
        "application_id": str(application_id),
        "actor_id": str(account),
        "actor_kind": "Candidate",
        "idempotency_key": f"placement:{application_id}",
    }
    first = await live.post(PLACEMENT_URL, json=body, headers=KEY)
    assert first.status_code == 200
    assert first.json() == {"lifecycle_state": "Placed", "already_placed": False}
    second = await live.post(PLACEMENT_URL, json=body, headers=KEY)
    assert second.status_code == 200
    assert second.json() == {"lifecycle_state": "Placed", "already_placed": True}

    placed = await db_session.scalar(
        select(func.count())
        .select_from(CandidateTimelineEntry)
        .where(
            CandidateTimelineEntry.record_id == record_id,
            CandidateTimelineEntry.event_type == TimelineEventType.PLACED,
        )
    )
    assert placed == 1

    unknown = await live.post(
        PLACEMENT_URL, json={**body, "account_identifier": str(missing)}, headers=KEY
    )
    assert unknown.status_code == 404


@pytest.mark.integration
@requires_db
async def test_placement_conflict_end_to_end(live: AsyncClient, db_session: AsyncSession) -> None:
    account, application_id = uuid.uuid4(), uuid.uuid4()
    record = await make_record(db_session, str(account), lifecycle_state=LifecycleState.DECLINED)
    response = await live.post(
        PLACEMENT_URL,
        json={
            "account_identifier": str(account),
            "application_id": str(application_id),
            "actor_id": "system",
            "actor_kind": "System",
            "idempotency_key": f"placement:{application_id}",
        },
        headers=KEY,
    )
    assert response.status_code == 409
    assert response.json() == {"current_state": "Declined"}
    await db_session.refresh(record)
    assert record.lifecycle_state is LifecycleState.DECLINED
