"""The candidate-service Admin_Workspace routes over HTTP
(admin-dashboard-and-analytics 1.1, 1.4, 2.2, 2.5, 2.8, 3, 4, 6, 7).

A rolled-back database and injected sessions. Rows left by other suites may
exist, so every check looks at this test's own records.
"""

import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_candidate_activity_source, get_clock, get_current_session
from app.clients.application_activity import CandidateActivityUnavailableError
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import (
    LifecycleState,
    MeetingFormat,
    MeetingStatus,
    SchedulingRequestStatus,
    TimelineEventType,
)
from app.models.file_view_audit import FileViewAuditEntry
from app.models.meeting import Meeting
from app.models.scheduling_request import SchedulingRequest
from app.services.session import Session
from tests.conftest import requires_db
from tests.factories import ADMIN, REFERRER, candidate, make_record, settings

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/admin/dashboard"
TZ = ZoneInfo("Asia/Jerusalem")
NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)  # 12:00 in Israel
S = LifecycleState
E = TimelineEventType
FORBIDDEN_KEYS = {
    "contact_email",
    "phone_number",
    "email",
    "phone",
    "format_detail",
    "write_up",
    "admin_notes",
    "notes",
    "decline_message",
}


class FakeActivity:
    def __init__(self) -> None:
        self.found: dict[str, datetime] = {}
        self.fail = False
        self.calls: list[list[str]] = []

    async def last_activity(self, account_ids: Sequence[str]) -> Mapping[str, datetime]:
        self.calls.append(list(account_ids))
        if self.fail:
            raise CandidateActivityUnavailableError("application-service request failed")
        return {a: self.found[a] for a in account_ids if a in self.found}


class Harness:
    def __init__(self, app: FastAPI, client: AsyncClient, db: AsyncSession) -> None:
        self.app = app
        self.client = client
        self.db = db
        self.activity = FakeActivity()
        self.tag = f"zq{uuid.uuid4().hex[:10]}"

        async def session_override() -> AsyncIterator[AsyncSession]:
            yield db

        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[get_settings] = lambda: settings()
        app.dependency_overrides[get_clock] = lambda: lambda: NOW
        app.dependency_overrides[get_candidate_activity_source] = lambda: self.activity
        self.act_as(ADMIN)

    def act_as(self, session: Session | None) -> None:
        if session is None:
            self.app.dependency_overrides.pop(get_current_session, None)
        else:
            self.app.dependency_overrides[get_current_session] = lambda: session

    async def get(self, path: str, **params: Any) -> Any:
        return await self.client.get(f"{BASE}{path}", params=params)

    async def record(
        self,
        name: str,
        state: LifecycleState,
        *,
        created_at: datetime = NOW - timedelta(days=60),
        **fields: Any,
    ) -> CandidateRecord:
        return await make_record(
            self.db,
            account=str(uuid.uuid4()),
            full_name=f"{name} {self.tag}",
            lifecycle_state=state,
            created_at=created_at,
            **fields,
        )

    async def entry(
        self,
        record: CandidateRecord,
        event: TimelineEventType,
        at: datetime,
        *,
        to_state: LifecycleState | None = None,
        actor: str = "admin-1",
    ) -> None:
        last = await self.db.scalar(
            select(func.max(CandidateTimelineEntry.seq)).where(
                CandidateTimelineEntry.record_id == record.id
            )
        )
        self.db.add(
            CandidateTimelineEntry(
                id=uuid.uuid4(),
                seq=(last or 0) + 1,
                record_id=record.id,
                event_type=event,
                to_state=to_state,
                actor_id=actor,
                created_at=at,
            )
        )
        await self.db.commit()

    async def meeting(
        self, record: CandidateRecord, start: datetime, status: MeetingStatus
    ) -> uuid.UUID:
        request = SchedulingRequest(
            id=uuid.uuid4(),
            record_id=record.id,
            status=SchedulingRequestStatus.CONFIRMED,
            proposed_by_account_id="admin-1",
            meeting_format=MeetingFormat.VIDEO,
            format_detail="https://meet.example/secret",
        )
        self.db.add(request)
        await self.db.flush()
        meeting = Meeting(
            id=uuid.uuid4(),
            record_id=record.id,
            scheduling_request_id=request.id,
            owner_admin_account_id="admin-1",
            start_utc=start,
            duration_minutes=30,
            meeting_format=MeetingFormat.VIDEO,
            format_detail="https://meet.example/secret",
            status=status,
        )
        self.db.add(meeting)
        await self.db.commit()
        return meeting.id

    def mine(self, items: list[dict[str, Any]], key: str = "full_name") -> list[str]:
        return [item[key].split(" ")[0] for item in items if self.tag in item[key]]


@pytest.fixture
async def h(db_session: AsyncSession) -> AsyncIterator[Harness]:
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Harness(app, client, db_session)


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


# --- Registered queue ---------------------------------------------------------------


async def test_registered_queue_oldest_entry_first_including_a_re_registration(
    h: Harness,
) -> None:
    early = await h.record("Early", S.REGISTERED)
    await h.entry(early, E.REGISTERED, NOW - timedelta(days=5), to_state=S.REGISTERED)
    late = await h.record("Late", S.REGISTERED)
    await h.entry(late, E.REGISTERED, NOW - timedelta(days=2), to_state=S.REGISTERED)
    # Registered long ago, declined, re-registered yesterday: queues from yesterday.
    again = await h.record("Again", S.REGISTERED)
    await h.entry(again, E.REGISTERED, NOW - timedelta(days=200), to_state=S.REGISTERED)
    await h.entry(again, E.DECLINED, NOW - timedelta(days=190), to_state=S.DECLINED)
    await h.entry(again, E.REREGISTERED, NOW - timedelta(days=1), to_state=S.REGISTERED)
    await h.record("Reviewing", S.UNDER_REVIEW)

    response = await h.get("/queue/registered")

    assert response.status_code == 200
    body = response.json()
    assert h.mine(body) == ["Early", "Late", "Again"]
    again_item = next(i for i in body if i["record_id"] == str(again.id))
    assert datetime.fromisoformat(again_item["waiting_since"]) == NOW - timedelta(days=1)


# --- inactive candidates ------------------------------------------------------------


async def test_inactive_candidates_follow_candidate_activity_only(h: Harness) -> None:
    quiet = await h.record("Quiet", S.APPROVED_ACTIVE)
    await h.entry(quiet, E.APPROVED, NOW - timedelta(days=30), to_state=S.APPROVED_ACTIVE)
    # HL keeps acting on this one; that does not reset the clock (2.2).
    chased = await h.record("Chased", S.APPROVED_ACTIVE)
    await h.entry(chased, E.APPROVED, NOW - timedelta(days=20), to_state=S.APPROVED_ACTIVE)
    await h.entry(chased, E.CV_UPLOADED, NOW - timedelta(days=1), actor="admin-1")
    # Uploaded a CV themselves three days ago.
    busy = await h.record("Busy", S.APPROVED_ACTIVE)
    await h.entry(busy, E.APPROVED, NOW - timedelta(days=40), to_state=S.APPROVED_ACTIVE)
    await h.entry(busy, E.CV_UPLOADED, NOW - timedelta(days=3), actor=busy.account_identifier)
    # Changed an application status yesterday (from application-service).
    applying = await h.record("Applying", S.APPROVED_ACTIVE)
    await h.entry(applying, E.APPROVED, NOW - timedelta(days=50), to_state=S.APPROVED_ACTIVE)
    h.activity.found[applying.account_identifier] = NOW - timedelta(days=1)
    # Approved 13 days ago: not yet.
    fresh = await h.record("Fresh", S.APPROVED_ACTIVE)
    await h.entry(fresh, E.APPROVED, NOW - timedelta(days=13), to_state=S.APPROVED_ACTIVE)
    await h.record("Placed", S.PLACED)

    response = await h.get("/attention/candidates")

    assert response.status_code == 200
    body = response.json()
    assert h.mine(body) == ["Quiet", "Chased"]
    quiet_item = next(i for i in body if i["record_id"] == str(quiet.id))
    assert quiet_item["days"] == 30 and quiet_item["last_activity_at"] is None


async def test_activity_unavailable_is_503_for_that_rule_only(h: Harness) -> None:
    await h.record("Someone", S.APPROVED_ACTIVE)
    h.activity.fail = True

    response = await h.get("/attention/candidates")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "activity_unavailable"
    assert (await h.get("/queue/registered")).status_code == 200
    assert (await h.get("/today")).status_code == 200


# --- Today -------------------------------------------------------------------------


async def test_today_lists_confirmed_meetings_of_the_local_day_by_start(h: Harness) -> None:
    # At most one Confirmed meeting per record exists, so each meeting has its own.
    async def meet(name: str, start: datetime, status: MeetingStatus) -> tuple[str, uuid.UUID]:
        record = await h.record(name, S.ONE_ON_ONE_SCHEDULED)
        return str(record.id), await h.meeting(record, start, status)

    late_record, late = await meet(
        "Late", datetime(2026, 11, 28, 23, 30, tzinfo=TZ), MeetingStatus.CONFIRMED
    )
    early_record, early = await meet(
        "Early", datetime(2026, 11, 28, 9, 0, tzinfo=TZ), MeetingStatus.CONFIRMED
    )
    others = [
        (
            await meet(
                "Cancelled", datetime(2026, 11, 28, 11, 0, tzinfo=TZ), MeetingStatus.CANCELLED
            )
        )[0],
        (await meet("Tomorrow", datetime(2026, 11, 29, 0, 30, tzinfo=TZ), MeetingStatus.CONFIRMED))[
            0
        ],
        (
            await meet(
                "Yesterday", datetime(2026, 11, 27, 23, 59, tzinfo=TZ), MeetingStatus.CONFIRMED
            )
        )[0],
    ]

    response = await h.get("/today")

    assert response.status_code == 200
    ours = {early_record, late_record, *others}
    mine = [i for i in response.json() if i["record_id"] in ours]
    assert [i["meeting_id"] for i in mine] == [str(early), str(late)]
    assert mine[0]["candidate_name"] == f"Early {h.tag}"
    assert mine[0]["format"] == "video" and mine[0]["duration_minutes"] == 30
    assert "meet.example" not in response.text


# --- Pipeline ----------------------------------------------------------------------


async def test_counts_equal_the_sum_over_all_pages_with_and_without_declined(
    h: Harness,
) -> None:
    states = list(S)
    for index in range(120):
        await h.record(f"P{index}", states[index % len(states)])

    for include_declined in (False, True):
        counts = (
            await h.get("/pipeline/counts", include_declined=include_declined, q=h.tag)
        ).json()["counts"]
        assert ("Declined" in counts) is include_declined
        seen: dict[str, int] = {}
        cursor: str | None = None
        pages = 0
        while True:
            params: dict[str, Any] = {"q": h.tag, "limit": 25, "include_declined": include_declined}
            if cursor:
                params["cursor"] = cursor
            body = (await h.get("/pipeline", **params)).json()
            for item in body["items"]:
                seen[item["lifecycle_state"]] = seen.get(item["lifecycle_state"], 0) + 1
            pages += 1
            cursor = body["next_cursor"]
            if cursor is None:
                break
        assert pages > 1
        assert {k: v for k, v in counts.items() if v} == seen
        assert sum(counts.values()) == (120 if include_declined else 100)


async def test_pipeline_items_state_search_and_partial_activity(h: Harness) -> None:
    dana = await h.record("Dana", S.UNDER_REVIEW)
    await h.entry(dana, E.MOVED_TO_REVIEW, NOW - timedelta(days=4), to_state=S.UNDER_REVIEW)
    await h.entry(dana, E.CV_UPLOADED, NOW - timedelta(days=2), actor=dana.account_identifier)
    await h.record("Omar", S.REGISTERED)

    body = (await h.get("/pipeline", q=f"Dana {h.tag}")).json()
    [item] = body["items"]
    assert item["record_id"] == str(dana.id) and item["lifecycle_state"] == "Under_Review"
    assert datetime.fromisoformat(item["entered_state_at"]) == NOW - timedelta(days=4)
    assert datetime.fromisoformat(item["last_activity_at"]) == NOW - timedelta(days=2)
    assert item["activity_partial"] is False
    only = (await h.get("/pipeline", q=h.tag, state="Registered")).json()["items"]
    assert h.mine(only) == ["Omar"]

    h.activity.fail = True
    partial = (await h.get("/pipeline", q=h.tag)).json()["items"]
    assert partial and all(i["activity_partial"] is True for i in partial)

    audits = await h.db.scalar(
        select(func.count())
        .select_from(FileViewAuditEntry)
        .where(FileViewAuditEntry.record_id == dana.id)
    )
    assert audits == 0  # the pipeline never records a file view (4.4)
    for bad in ({"limit": 0}, {"limit": 101}, {"cursor": "nope"}, {"state": "Hired"}):
        assert (await h.get("/pipeline", **bad)).status_code == 422, bad


# --- Analytics ---------------------------------------------------------------------


async def test_analytics_months_median_and_by_state(h: Harness) -> None:
    placed: list[CandidateRecord] = []
    for days_to_place, placed_at in (
        (10, datetime(2026, 9, 10, tzinfo=TZ)),
        (20, datetime(2026, 9, 20, tzinfo=TZ)),
        (30, datetime(2026, 11, 1, 0, 30, tzinfo=TZ)),  # 31 Oct in UTC, November here
    ):
        record = await h.record("Placed", S.PLACED)
        # Approved twice: the latest approval before the placement counts.
        await h.entry(record, E.APPROVED, placed_at - timedelta(days=200))
        await h.entry(record, E.APPROVED, placed_at - timedelta(days=days_to_place))
        await h.entry(record, E.PLACED, placed_at, to_state=S.PLACED)
        placed.append(record)

    response = await h.get("/analytics/candidates", **{"from": "2026-09-01", "to": "2026-11-30"})

    assert response.status_code == 200
    body = response.json()
    months = {m["month"]: m["placed"] for m in body["placed_per_month"]}
    assert list(months) == ["2026-09", "2026-10", "2026-11"]
    assert months["2026-09"] >= 2 and months["2026-11"] >= 1
    assert set(body["by_state"]) == {s.value for s in S}
    assert body["placements_in_period"] >= 3
    assert body["median_days_to_placed"] is not None

    default = (await h.get("/analytics/candidates")).json()
    assert len(default["placed_per_month"]) == 12
    assert default["period"]["end"] == "2026-11-28"
    for bad in (
        {"from": "2026-05-02", "to": "2026-05-01"},
        {"from": "2023-01-01", "to": "2026-01-01"},
    ):
        response = await h.get("/analytics/candidates", **bad)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_period"


# --- access and privacy -----------------------------------------------------------


ROUTES = [
    "/queue/registered",
    "/attention/candidates",
    "/today",
    "/pipeline/counts",
    "/pipeline",
    "/analytics/candidates",
]


@pytest.mark.parametrize("path", ROUTES)
async def test_only_hl_admin(h: Harness, path: str) -> None:
    h.act_as(candidate("cand-x"))
    assert (await h.get(path)).status_code == 403
    h.act_as(REFERRER)
    assert (await h.get(path)).status_code == 403
    h.act_as(None)
    assert (await h.get(path)).status_code == 401
    assert h.activity.calls == []


async def test_no_contact_or_note_keys_anywhere(h: Harness) -> None:
    record = await h.record("Private", S.APPROVED_ACTIVE, contact_email="secret@example.com")
    await h.entry(record, E.APPROVED, NOW - timedelta(days=30), to_state=S.APPROVED_ACTIVE)
    await h.meeting(record, datetime(2026, 11, 28, 15, 0, tzinfo=TZ), MeetingStatus.CONFIRMED)
    for path in ROUTES:
        response = await h.get(path, **({"q": h.tag} if path.startswith("/pipeline") else {}))
        assert response.status_code == 200, (path, response.text)
        assert not _keys(response.json()) & FORBIDDEN_KEYS, path
        assert "secret@example.com" not in response.text and "+972" not in response.text
