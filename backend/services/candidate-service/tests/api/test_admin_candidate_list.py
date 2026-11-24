"""GET /admin/candidates (ui-integration-and-demo-readiness 6.1, 6.2, 6.11, 7.9, 13.7).

A rolled-back database and injected sessions. Every test names its records with
a unique token and searches by it, so rows left by other suites do not count.
"""

import base64
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session, get_notifier
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.enums import LifecycleState, ViewType
from app.models.file_view_audit import FileViewAuditEntry
from app.schemas.candidate import CandidateRecordAdmin
from app.services.session import Session
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, REFERRER, candidate, make_record, settings
from tests.fakes.recording import RecordingNotifier

pytestmark = [pytest.mark.integration, requires_db]

URL = "/admin/candidates"


class Harness:
    def __init__(self, app: FastAPI, client: AsyncClient, db: AsyncSession) -> None:
        self.app = app
        self.client = client
        self.db = db

        async def session_override() -> AsyncIterator[AsyncSession]:
            yield db

        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[get_settings] = lambda: settings()
        app.dependency_overrides[get_notifier] = RecordingNotifier

    def act_as(self, session: Session | None) -> None:
        if session is None:
            self.app.dependency_overrides.pop(get_current_session, None)
        else:
            self.app.dependency_overrides[get_current_session] = lambda: session

    async def get(self, **params: Any) -> Any:
        response = await self.client.get(URL, params=params)
        return response


@pytest.fixture
async def h(db_session: AsyncSession) -> AsyncIterator[Harness]:
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        harness = Harness(app, client, db_session)
        harness.act_as(ADMIN)
        yield harness


def token() -> str:
    return f"zq{uuid.uuid4().hex[:10]}"


async def seed(
    db: AsyncSession, tag: str, names_and_states: list[tuple[str, LifecycleState]]
) -> list[uuid.UUID]:
    ids = []
    for index, (name, state) in enumerate(names_and_states):
        record = await make_record(
            db,
            account=f"acc-{tag}-{index}",
            full_name=f"{name} {tag}",
            lifecycle_state=state,
            created_at=NOW + timedelta(minutes=index),
        )
        ids.append(record.id)
    return ids


async def test_filters_by_state_and_searches_by_name(h: Harness) -> None:
    tag = token()
    ids = await seed(
        h.db,
        tag,
        [
            ("Sara", LifecycleState.REGISTERED),
            ("Omar", LifecycleState.UNDER_REVIEW),
            ("sarah", LifecycleState.REGISTERED),
        ],
    )
    body = (await h.get(q=tag, state="Registered")).json()
    assert [item["id"] for item in body["items"]] == [str(ids[0]), str(ids[2])]
    assert body["total"] == 2
    assert body["next_cursor"] is None

    body = (await h.get(q=f"SARA {tag.upper()}")).json()  # case-insensitive
    assert [item["id"] for item in body["items"]] == [str(ids[0])]

    body = (await h.get(q=tag)).json()
    assert body["total"] == 3


async def test_search_treats_percent_and_underscore_literally(h: Harness) -> None:
    tag = token()
    ids = await seed(
        h.db,
        tag,
        [("50%_off", LifecycleState.REGISTERED), ("50xxoff", LifecycleState.REGISTERED)],
    )
    body = (await h.get(q=f"50%_off {tag}")).json()
    assert [item["id"] for item in body["items"]] == [str(ids[0])]


async def test_pages_in_stable_order_with_tie_breaker(h: Harness) -> None:
    tag = token()
    same_time = NOW + timedelta(days=1)
    ids = []
    for index in range(5):
        record = await make_record(
            h.db, account=f"acc-{tag}-{index}", full_name=f"Dana {tag}", created_at=same_time
        )
        ids.append(record.id)
    expected = [str(i) for i in sorted(ids, key=str)]

    seen: list[str] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"q": tag, "limit": 2}
        if cursor:
            params["cursor"] = cursor
        body = (await h.get(**params)).json()
        assert body["total"] == 5
        seen += [item["id"] for item in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert seen == expected
    again = (await h.get(q=tag, limit=100)).json()
    assert [item["id"] for item in again["items"]] == expected


async def test_default_page_size_is_25(h: Harness) -> None:
    tag = token()
    await seed(h.db, tag, [("Lina", LifecycleState.REGISTERED)] * 27)
    body = (await h.get(q=tag)).json()
    assert len(body["items"]) == 25
    assert body["total"] == 27
    assert body["next_cursor"] is not None


@pytest.mark.parametrize(
    "params",
    [
        {"state": "Nope"},
        {"q": ""},
        {"q": "x" * 101},
        {"limit": -1},
        {"limit": 101},
        {"cursor": "not-a-cursor"},
        {"cursor": base64.urlsafe_b64encode(b"2026-01-01T00:00:00|x").decode()},
    ],
)
async def test_rejects_invalid_parameters(h: Harness, params: dict[str, Any]) -> None:
    response = await h.get(**params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_limit_zero_returns_total_only_and_records_no_view(h: Harness) -> None:
    tag = token()
    ids = await seed(h.db, tag, [("Maya", LifecycleState.REGISTERED)] * 2)
    body = (await h.get(q=tag, limit=0)).json()
    assert body == {"items": [], "next_cursor": None, "total": 2}
    rows = await h.db.scalars(
        select(FileViewAuditEntry).where(FileViewAuditEntry.record_id.in_(ids))
    )
    assert rows.all() == []


async def test_records_a_file_view_for_each_returned_item(h: Harness) -> None:
    tag = token()
    ids = await seed(h.db, tag, [("Noa", LifecycleState.REGISTERED)] * 3)
    await h.get(q=tag, limit=2)
    rows = (
        await h.db.scalars(select(FileViewAuditEntry).where(FileViewAuditEntry.record_id.in_(ids)))
    ).all()
    assert sorted((row.record_id, row.view_type, row.admin_identifier) for row in rows) == sorted(
        (rid, ViewType.FILE, "admin-1") for rid in ids[:2]
    )


async def test_requires_a_session(h: Harness) -> None:
    h.act_as(None)
    response = await h.get()
    assert response.status_code == 401


@pytest.mark.parametrize("session", [candidate(), REFERRER])
async def test_forbids_candidate_and_referrer(h: Harness, session: Session) -> None:
    h.act_as(session)
    response = await h.get()
    assert response.status_code == 403
    assert "items" not in response.json()


async def test_excludes_erased_and_non_current_records(h: Harness) -> None:
    tag = token()
    live = await make_record(h.db, account=f"a-{tag}", full_name=f"Live {tag}")
    await make_record(h.db, account=f"b-{tag}", full_name=f"Erased {tag}", erased_at=NOW)
    old = await make_record(
        h.db,
        account=f"c-{tag}",
        full_name=f"Old {tag}",
        lifecycle_state=LifecycleState.DECLINED,
    )
    old.is_current = False
    await h.db.commit()
    body = (await h.get(q=tag)).json()
    assert [item["id"] for item in body["items"]] == [str(live.id)]
    assert body["total"] == 1


async def test_items_carry_the_admin_record_fields(h: Harness) -> None:
    tag = token()
    await seed(h.db, tag, [("Rana", LifecycleState.REGISTERED)])
    body = (await h.get(q=tag)).json()
    assert set(body) == {"items", "next_cursor", "total"}
    assert set(body["items"][0]) == set(CandidateRecordAdmin.model_fields)


@pytest.mark.parametrize("path", ["/admin/meetings/pending-outcome", "/admin/meetings"])
@pytest.mark.parametrize("session", [candidate(), REFERRER])
async def test_meeting_lists_forbid_non_admins(h: Harness, session: Session, path: str) -> None:
    h.act_as(session)
    response = await h.client.get(path, params={"day": "2026-11-09", "utc_offset_minutes": 0})
    assert response.status_code == 403
