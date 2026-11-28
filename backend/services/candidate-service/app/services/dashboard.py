"""DashboardService: the candidate parts of the Admin_Workspace
(admin-dashboard-and-analytics 1.1, 1.4, 2.2, 3, 4, 6.1, 6.3, 6.4, 6.9, 7).

Read-only: nothing here changes a record, writes a timeline entry or records a
file view (2.9, 4.4). Every method re-checks the HL_Admin role, independently of
the router dependency (7.1). Responses carry names, states, dates and counts
only (7.4).
"""

import statistics
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import Select, and_, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.application_activity import (
    CandidateActivitySource,
    CandidateActivityUnavailableError,
)
from app.core.clock import Clock
from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import LifecycleState, MeetingStatus, TimelineEventType
from app.models.meeting import Meeting
from app.schemas.dashboard import (
    CandidateAnalytics,
    InactiveCandidate,
    MonthCount,
    Period,
    PipelineCounts,
    PipelineItem,
    PipelinePage,
    QueueCandidate,
    TodayMeeting,
)
from app.services.business_day import day_window, local_date, month_of, months_between
from app.services.candidates import decode_list_cursor, encode_list_cursor
from app.services.errors import ActivityUnavailable, Forbidden, InvalidPeriod, ValidationFailed
from app.services.session import Session

SECONDS_PER_DAY = 86_400
DEFAULT_PIPELINE_LIMIT = 25
MAX_PIPELINE_LIMIT = 100
MAX_QUERY_LENGTH = 100
# Fewer placements than this give no median (6.9).
MIN_MEDIAN_SAMPLE = 3
MAX_PERIOD_MONTHS = 36
DEFAULT_PERIOD_MONTHS = 12


def _require_admin(session: Session) -> None:
    """The service-layer role check, independent of the router dependency (7.1)."""
    if not session.is_admin:
        raise Forbidden()


def whole_days(since: datetime, now: datetime) -> int:
    """Whole days from ``since`` to ``now``, rounded down; never negative."""
    return max(0, int((now - since).total_seconds() // SECONDS_PER_DAY))


def median_days(pairs: Sequence[tuple[datetime, datetime]]) -> float | None:
    """Median of (placed - approved) in days, one decimal; None below the sample (6.9)."""
    if len(pairs) < MIN_MEDIAN_SAMPLE:
        return None
    days = [(placed - approved).total_seconds() / SECONDS_PER_DAY for approved, placed in pairs]
    return round(statistics.median(days), 1)


def latest_before(times: Sequence[datetime], moment: datetime) -> datetime | None:
    """The latest of ``times`` at or before ``moment``."""
    earlier = [t for t in times if t <= moment]
    return max(earlier) if earlier else None


def resolve_period(start: date | None, end: date | None, today: date) -> Period:
    """The analytics period: by default the last twelve months, this month included (6.6)."""
    end = end or today
    if start is None:
        year, month = end.year, end.month - (DEFAULT_PERIOD_MONTHS - 1)
        while month < 1:
            year, month = year - 1, month + 12
        start = date(year, month, 1)
    if end < start or len(months_between(start, end)) > MAX_PERIOD_MONTHS:
        raise InvalidPeriod(field="from")
    return Period(start=start, end=end)


@dataclass(frozen=True)
class _Activity:
    found: Mapping[str, datetime]
    partial: bool


class DashboardService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        clock: Clock,
        tz: ZoneInfo,
        inactive_days: int,
        activity: CandidateActivitySource,
    ) -> None:
        self._db = db
        self._clock = clock
        self._tz = tz
        self._inactive_days = inactive_days
        self._activity = activity

    # --- shared queries ----------------------------------------------------------

    @staticmethod
    def _live() -> Select[tuple[CandidateRecord]]:
        """Current, non-erased records."""
        return select(CandidateRecord).where(
            CandidateRecord.is_current.is_(True), CandidateRecord.erased_at.is_(None)
        )

    async def _entered_state(self, records: Sequence[CandidateRecord]) -> dict[uuid.UUID, datetime]:
        """Per record, the latest entry into its current state (the review-queue rule)."""
        if not records:
            return {}
        rows = await self._db.execute(
            select(CandidateTimelineEntry.record_id, func.max(CandidateTimelineEntry.created_at))
            .join(CandidateRecord, CandidateRecord.id == CandidateTimelineEntry.record_id)
            .where(
                CandidateTimelineEntry.record_id.in_([r.id for r in records]),
                CandidateTimelineEntry.to_state == CandidateRecord.lifecycle_state,
            )
            .group_by(CandidateTimelineEntry.record_id)
        )
        found = {record_id: at for record_id, at in rows.all()}
        return {r.id: found.get(r.id, r.created_at) for r in records}

    async def _timeline_activity(
        self, records: Sequence[CandidateRecord]
    ) -> dict[uuid.UUID, datetime]:
        """Per record, the newest timeline entry the Candidate made themselves (2.2)."""
        if not records:
            return {}
        rows = await self._db.execute(
            select(CandidateTimelineEntry.record_id, func.max(CandidateTimelineEntry.created_at))
            .join(CandidateRecord, CandidateRecord.id == CandidateTimelineEntry.record_id)
            .where(
                CandidateTimelineEntry.record_id.in_([r.id for r in records]),
                CandidateTimelineEntry.actor_id == CandidateRecord.account_identifier,
            )
            .group_by(CandidateTimelineEntry.record_id)
        )
        return {record_id: at for record_id, at in rows.all()}

    async def _application_activity(
        self, records: Sequence[CandidateRecord], *, required: bool
    ) -> _Activity:
        await self._db.commit()  # no transaction is held across the peer call
        if not records:
            return _Activity(found={}, partial=False)
        try:
            found = await self._activity.last_activity([r.account_identifier for r in records])
        except CandidateActivityUnavailableError as exc:
            if required:
                raise ActivityUnavailable() from exc
            return _Activity(found={}, partial=True)
        return _Activity(found=found, partial=False)

    @staticmethod
    def _last_activity(
        record: CandidateRecord, timeline: Mapping[uuid.UUID, datetime], activity: _Activity
    ) -> datetime | None:
        candidates = [
            at
            for at in (timeline.get(record.id), activity.found.get(record.account_identifier))
            if at is not None
        ]
        return max(candidates) if candidates else None

    # --- Home_Dashboard ----------------------------------------------------------

    async def registered_queue(self, *, session: Session) -> list[QueueCandidate]:
        """Registered records, longest waiting first by their latest entry into
        Registered, so a re-registered record queues from its new entry (1.1, 1.4)."""
        _require_admin(session)
        records = list(
            (
                await self._db.scalars(
                    self._live().where(CandidateRecord.lifecycle_state == LifecycleState.REGISTERED)
                )
            ).all()
        )
        entered = await self._entered_state(records)
        records.sort(key=lambda r: (entered[r.id], str(r.id)))
        return [
            QueueCandidate(record_id=r.id, full_name=r.full_name, waiting_since=entered[r.id])
            for r in records
        ]

    async def inactive_candidates(self, *, session: Session) -> list[InactiveCandidate]:
        """Approved_Active records whose last Candidate_Activity, or else their entry
        into Approved_Active, is at least the threshold old; longest first (2.2, 2.5).

        503 ``activity_unavailable`` when application activity cannot be read (7.6).
        """
        _require_admin(session)
        now = self._clock()
        records = list(
            (
                await self._db.scalars(
                    self._live().where(
                        CandidateRecord.lifecycle_state == LifecycleState.APPROVED_ACTIVE
                    )
                )
            ).all()
        )
        entered = await self._entered_state(records)
        timeline = await self._timeline_activity(records)
        activity = await self._application_activity(records, required=True)
        items: list[InactiveCandidate] = []
        for record in records:
            last = self._last_activity(record, timeline, activity)
            since = max(last, entered[record.id]) if last is not None else entered[record.id]
            days = whole_days(since, now)
            if days >= self._inactive_days:
                items.append(
                    InactiveCandidate(
                        record_id=record.id,
                        full_name=record.full_name,
                        last_activity_at=last,
                        days=days,
                    )
                )
        items.sort(key=lambda item: (-item.days, str(item.record_id)))
        return items

    async def today(self, *, session: Session) -> list[TodayMeeting]:
        """Confirmed one-on-ones starting today in the Business_Day_Timezone, by start
        time; cancelled and rescheduled-away meetings never match (3.1, 3.2, 3.5)."""
        _require_admin(session)
        start, end = day_window(local_date(self._clock(), self._tz), self._tz)
        rows = await self._db.execute(
            select(Meeting, CandidateRecord.full_name)
            .join(CandidateRecord, CandidateRecord.id == Meeting.record_id)
            .where(
                Meeting.status == MeetingStatus.CONFIRMED,
                Meeting.start_utc >= start,
                Meeting.start_utc < end,
                CandidateRecord.erased_at.is_(None),
            )
            .order_by(Meeting.start_utc, Meeting.id)
        )
        return [
            TodayMeeting(
                meeting_id=meeting.id,
                record_id=meeting.record_id,
                candidate_name=name,
                start=meeting.start_utc,
                duration_minutes=meeting.duration_minutes,
                format=meeting.meeting_format,
                owner_admin_account_id=meeting.owner_admin_account_id,
            )
            for meeting, name in rows.all()
        ]

    # --- Pipeline_View -----------------------------------------------------------

    def _pipeline_query(
        self, *, state: LifecycleState | None, q: str | None, include_declined: bool
    ) -> Select[tuple[CandidateRecord]]:
        query = self._live()
        if state is not None:
            query = query.where(CandidateRecord.lifecycle_state == state)
        elif not include_declined:
            query = query.where(CandidateRecord.lifecycle_state != LifecycleState.DECLINED)
        if q is not None:
            if not 1 <= len(q) <= MAX_QUERY_LENGTH:
                raise ValidationFailed("q must be 1 to 100 characters.", field="q")
            query = query.where(CandidateRecord.full_name.icontains(q, autoescape=True))
        return query

    async def pipeline_counts(
        self, *, session: Session, include_declined: bool, q: str | None = None
    ) -> PipelineCounts:
        """Records per state over the whole filter, never one page (4.1, 4.7)."""
        _require_admin(session)
        sub = self._pipeline_query(state=None, q=q, include_declined=include_declined).subquery()
        rows = await self._db.execute(
            select(sub.c.lifecycle_state, func.count()).group_by(sub.c.lifecycle_state)
        )
        found = {state: int(count) for state, count in rows.all()}
        states = [s for s in LifecycleState if include_declined or s is not LifecycleState.DECLINED]
        return PipelineCounts(counts={s: found.get(s, 0) for s in states})

    async def pipeline_page(
        self,
        *,
        session: Session,
        state: LifecycleState | None,
        q: str | None,
        include_declined: bool,
        limit: int = DEFAULT_PIPELINE_LIMIT,
        cursor: str | None = None,
    ) -> PipelinePage:
        """One keyset page in ``(created_at, id)`` order, as the candidate directory
        (4.3, 4.5, 4.6). Never records a file view (4.4)."""
        _require_admin(session)
        if not 1 <= limit <= MAX_PIPELINE_LIMIT:
            raise ValidationFailed("limit must be between 1 and 100.", field="limit")
        query = self._pipeline_query(state=state, q=q, include_declined=include_declined)
        if cursor is not None:
            after_created, after_id = decode_list_cursor(cursor)
            query = query.where(
                tuple_(CandidateRecord.created_at, CandidateRecord.id)
                > tuple_(after_created, after_id)
            )
        rows = list(
            (
                await self._db.scalars(
                    query.order_by(CandidateRecord.created_at, CandidateRecord.id).limit(limit + 1)
                )
            ).all()
        )
        records = rows[:limit]
        next_cursor = (
            encode_list_cursor(records[-1].created_at, records[-1].id)
            if len(rows) > limit
            else None
        )
        entered = await self._entered_state(records)
        timeline = await self._timeline_activity(records)
        activity = await self._application_activity(records, required=False)
        return PipelinePage(
            items=[
                PipelineItem(
                    record_id=r.id,
                    full_name=r.full_name,
                    lifecycle_state=r.lifecycle_state,
                    entered_state_at=entered[r.id],
                    last_activity_at=self._last_activity(r, timeline, activity),
                    activity_partial=activity.partial,
                )
                for r in records
            ],
            next_cursor=next_cursor,
        )

    # --- Analytics_View ----------------------------------------------------------

    async def candidate_analytics(
        self, *, session: Session, start: date | None, end: date | None
    ) -> CandidateAnalytics:
        """Records per state now, placements per month of the period (every month,
        zeros included) and the median days from approval to placement (6.1, 6.3,
        6.4, 6.9)."""
        _require_admin(session)
        period = resolve_period(start, end, local_date(self._clock(), self._tz))
        window_start, _ = day_window(period.start, self._tz)
        _, window_end = day_window(period.end, self._tz)

        live = self._live().subquery()
        by_state_rows = await self._db.execute(
            select(live.c.lifecycle_state, func.count()).group_by(live.c.lifecycle_state)
        )
        found = {state: int(count) for state, count in by_state_rows.all()}
        by_state = {s: found.get(s, 0) for s in LifecycleState}

        placed_rows = (
            await self._db.execute(
                select(CandidateTimelineEntry.record_id, CandidateTimelineEntry.created_at)
                .join(CandidateRecord, CandidateRecord.id == CandidateTimelineEntry.record_id)
                .where(
                    CandidateTimelineEntry.event_type == TimelineEventType.PLACED,
                    CandidateTimelineEntry.created_at >= window_start,
                    CandidateTimelineEntry.created_at < window_end,
                    CandidateRecord.erased_at.is_(None),
                )
            )
        ).all()
        months = dict.fromkeys(months_between(period.start, period.end), 0)
        for _, placed_at in placed_rows:
            key = month_of(placed_at, self._tz)
            if key in months:
                months[key] += 1

        record_ids = list({record_id for record_id, _ in placed_rows})
        approvals: dict[uuid.UUID, list[datetime]] = {}
        if record_ids:
            approved_rows = await self._db.execute(
                select(CandidateTimelineEntry.record_id, CandidateTimelineEntry.created_at).where(
                    and_(
                        CandidateTimelineEntry.record_id.in_(record_ids),
                        CandidateTimelineEntry.event_type == TimelineEventType.APPROVED,
                    )
                )
            )
            for record_id, at in approved_rows.all():
                approvals.setdefault(record_id, []).append(at)
        pairs: list[tuple[datetime, datetime]] = []
        for record_id, placed_at in placed_rows:
            approved_at = latest_before(approvals.get(record_id, []), placed_at)
            if approved_at is not None:
                pairs.append((approved_at, placed_at))

        return CandidateAnalytics(
            period=period,
            by_state=by_state,
            placed_per_month=[MonthCount(month=m, placed=n) for m, n in months.items()],
            median_days_to_placed=median_days(pairs),
            placements_in_period=len(placed_rows),
        )
