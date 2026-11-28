"""Pure Alert_Run rules (job-alerts 2.1; requirements 1.6, 2.1, 2.2, 2.4, 2.5).

Asia/Jerusalem in 2026: summer time starts on Friday 27 March at 02:00 (UTC+2 to
UTC+3, at 00:00 UTC) and ends on Sunday 25 October at 02:00 (back to UTC+2, at
23:00 UTC on 24 October).
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from app.models.candidate_snapshot import CandidateSnapshot
from app.services.job_alert_rules import business_date, choose_jobs, is_eligible, run_is_due

TZ = ZoneInfo("Asia/Jerusalem")
NINE = time(9, 0)


def utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


# --- business_date (2.1) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "day"),
    [
        # Winter, UTC+2: local midnight is 22:00 UTC.
        (utc(2026, 11, 28, 21, 59), date(2026, 11, 28)),
        (utc(2026, 11, 28, 22, 0), date(2026, 11, 29)),
        # Summer, UTC+3: local midnight is 21:00 UTC.
        (utc(2026, 7, 1, 20, 59), date(2026, 7, 1)),
        (utc(2026, 7, 1, 21, 0), date(2026, 7, 2)),
        # The night summer time starts: 02:00 becomes 03:00 on 27 March.
        (utc(2026, 3, 26, 21, 59), date(2026, 3, 26)),
        (utc(2026, 3, 26, 22, 0), date(2026, 3, 27)),
        (utc(2026, 3, 27, 0, 30), date(2026, 3, 27)),
        # The night summer time ends: midnight is still at UTC+3 ...
        (utc(2026, 10, 24, 20, 59), date(2026, 10, 24)),
        (utc(2026, 10, 24, 21, 0), date(2026, 10, 25)),
        # ... and 01:30 happens twice, both on 25 October.
        (utc(2026, 10, 24, 22, 30), date(2026, 10, 25)),
        (utc(2026, 10, 24, 23, 30), date(2026, 10, 25)),
    ],
)
def test_business_date_counts_the_day_in_the_business_timezone(now: datetime, day: date) -> None:
    assert business_date(now, TZ) == day


def test_business_date_is_the_same_for_any_offset_of_the_same_instant() -> None:
    instant = utc(2026, 11, 28, 22, 30)
    assert business_date(instant.astimezone(ZoneInfo("America/New_York")), TZ) == date(2026, 11, 29)


def test_a_naive_time_is_refused() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        business_date(datetime(2026, 11, 28, 9, 0), TZ)
    with pytest.raises(ValueError, match="timezone-aware"):
        run_is_due(datetime(2026, 11, 28, 9, 0), TZ, NINE, finished=False)


# --- run_is_due (2.4, 2.6) ----------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "at"),
    [
        # Winter, UTC+2: 09:00 local is 07:00 UTC.
        (utc(2026, 11, 28, 6, 59), utc(2026, 11, 28, 7, 0)),
        # Summer, UTC+3: 09:00 local is 06:00 UTC.
        (utc(2026, 7, 1, 5, 59), utc(2026, 7, 1, 6, 0)),
        # The day before summer time starts, still UTC+2.
        (utc(2026, 3, 26, 6, 59), utc(2026, 3, 26, 7, 0)),
        # The day it starts: already UTC+3 by 09:00.
        (utc(2026, 3, 27, 5, 59), utc(2026, 3, 27, 6, 0)),
        # The day before it ends, still UTC+3.
        (utc(2026, 10, 24, 5, 59), utc(2026, 10, 24, 6, 0)),
        # The day it ends: back to UTC+2 by 09:00.
        (utc(2026, 10, 25, 6, 59), utc(2026, 10, 25, 7, 0)),
    ],
)
def test_the_run_is_due_from_nine_local_time(before: datetime, at: datetime) -> None:
    assert not run_is_due(before, TZ, NINE, finished=False)
    assert run_is_due(at, TZ, NINE, finished=False)


def test_a_late_start_is_still_due_until_the_end_of_that_day() -> None:
    # 23:59 local on 28 November: the platform came up late, the run still happens (2.6).
    assert run_is_due(utc(2026, 11, 28, 21, 59), TZ, NINE, finished=False)
    # One minute later it is the next day, before 09:00: not due yet.
    assert not run_is_due(utc(2026, 11, 28, 22, 0), TZ, NINE, finished=False)


def test_a_finished_run_is_never_due_again_that_day() -> None:
    for now in (utc(2026, 11, 28, 7, 0), utc(2026, 11, 28, 12, 0), utc(2026, 11, 28, 21, 59)):
        assert not run_is_due(now, TZ, NINE, finished=True)


def test_the_configured_run_time_is_used() -> None:
    half_past_seven = time(7, 30)
    assert not run_is_due(utc(2026, 11, 28, 5, 29), TZ, half_past_seven, finished=False)
    assert run_is_due(utc(2026, 11, 28, 5, 30), TZ, half_past_seven, finished=False)


# --- choose_jobs (2.2, 2.5) ---------------------------------------------------------


@dataclass(frozen=True)
class Item:
    job_id: str
    score: float


def test_lists_the_ten_highest_and_counts_the_rest() -> None:
    items = [Item(f"job-{n:02d}", 70 + n) for n in range(12)]  # scores 70 to 81

    listed, more = choose_jobs(items, 10)

    assert [i.score for i in listed] == [81, 80, 79, 78, 77, 76, 75, 74, 73, 72]
    assert more == 2


def test_exactly_ten_lists_all_with_none_more() -> None:
    items = [Item(f"job-{n}", 70 + n) for n in range(10)]
    listed, more = choose_jobs(items, 10)
    assert len(listed) == 10 and more == 0


def test_fewer_than_the_limit_lists_all_highest_first() -> None:
    listed, more = choose_jobs([Item("a", 71), Item("b", 95), Item("c", 80)], 10)
    assert [i.job_id for i in listed] == ["b", "c", "a"] and more == 0


def test_equal_scores_are_ordered_by_job_id() -> None:
    items = [Item("c", 80), Item("a", 80), Item("b", 80), Item("d", 90)]
    listed, _ = choose_jobs(items, 3)
    assert [i.job_id for i in listed] == ["d", "a", "b"]


def test_no_items_lists_nothing() -> None:
    assert choose_jobs([], 10) == ([], 0)


def test_the_input_is_not_reordered() -> None:
    items = [Item("a", 71), Item("b", 95)]
    choose_jobs(items, 1)
    assert [i.job_id for i in items] == ["a", "b"]


def test_a_limit_below_one_is_refused() -> None:
    with pytest.raises(ValueError):
        choose_jobs([Item("a", 80)], 0)


# --- is_eligible (1.6) --------------------------------------------------------------

STATES = (
    "Registered",
    "Under_Review",
    "One_on_One_Scheduled",
    "Approved_Active",
    "Placed",
    "Declined",
)


def _snapshot(
    state: str, *, eligible: bool = True, facts: str | None = "facts-v1"
) -> CandidateSnapshot:
    return CandidateSnapshot(
        record_id="rec-1",
        account_identifier="acc-1",
        lifecycle_state=state,
        eligible=eligible,
        facts_version_id=facts,
        profile={},
    )


@pytest.mark.parametrize("state", STATES)
def test_only_approved_active_with_confirmed_facts_is_eligible(state: str) -> None:
    assert is_eligible(_snapshot(state)) is (state == "Approved_Active")


def test_placed_is_not_eligible_although_the_snapshot_flag_is_set() -> None:
    """The snapshot flag is for matching; a placed Candidate gets no alert (1.6)."""
    snapshot = _snapshot("Placed", eligible=True)
    assert snapshot.eligible and not is_eligible(snapshot)


def test_approved_active_without_confirmed_facts_is_not_eligible() -> None:
    assert not is_eligible(_snapshot("Approved_Active", facts=None))
    assert not is_eligible(_snapshot("Approved_Active", eligible=False))
