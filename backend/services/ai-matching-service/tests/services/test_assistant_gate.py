"""QuestionGate (ai-help-assistant 1.2, 1.3): length, daily limit, local day, purge.

The text checks and the local-day arithmetic need no database. Counting, the
refusal at the limit and the purge run against a real database and are skipped
without one, like every other integration test in this service.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assistant_usage import AssistantUsage
from app.services.assistant.gate import (
    USAGE_KEEP_DAYS,
    DailyLimitReached,
    QuestionEmpty,
    QuestionGate,
    QuestionTooLong,
    local_day,
    next_local_midnight,
    purge_old_usage,
)
from tests.conftest import requires_db

# 23:30 in Jerusalem in winter (UTC+2) and in summer (UTC+3).
WINTER_LATE = datetime(2026, 11, 26, 21, 30, tzinfo=UTC)
SUMMER_LATE = datetime(2026, 7, 1, 20, 30, tzinfo=UTC)


def _gate(
    db: Any = None, *, limit: int = 3, max_chars: int = 20, now: list[datetime]
) -> QuestionGate:
    return QuestionGate(db, daily_limit=limit, max_chars=max_chars, clock=lambda: now[0])


# --- no database ------------------------------------------------------------------


def test_question_is_trimmed() -> None:
    assert _gate(now=[WINTER_LATE]).check_text("  where am I?  ") == "where am I?"


@pytest.mark.parametrize("text", ["", "   ", "\n\t "])
def test_empty_question_is_refused(text: str) -> None:
    with pytest.raises(QuestionEmpty):
        _gate(now=[WINTER_LATE]).check_text(text)


def test_question_at_the_limit_passes_and_one_more_character_is_refused() -> None:
    gate = _gate(max_chars=20, now=[WINTER_LATE])
    assert gate.check_text("x" * 20) == "x" * 20
    with pytest.raises(QuestionTooLong) as raised:
        gate.check_text("x" * 21)
    assert raised.value.max_chars == 20


def test_length_counts_after_trimming() -> None:
    assert _gate(max_chars=5, now=[WINTER_LATE]).check_text("   hello   ") == "hello"


def test_arabic_and_hebrew_count_characters_not_bytes() -> None:
    gate = _gate(max_chars=10, now=[WINTER_LATE])
    assert gate.check_text("وين وصلت؟") == "وين وصلت؟"
    assert gate.check_text("מה הלאה?") == "מה הלאה?"


def test_local_day_follows_jerusalem_not_utc() -> None:
    assert local_day(WINTER_LATE) == date(2026, 11, 26)
    # 22:30 UTC is already the next day in Jerusalem.
    assert local_day(WINTER_LATE + timedelta(hours=1)) == date(2026, 11, 27)


@pytest.mark.parametrize(
    ("moment", "renews"),
    [
        (WINTER_LATE, datetime(2026, 11, 26, 22, 0, tzinfo=UTC)),
        (SUMMER_LATE, datetime(2026, 7, 1, 21, 0, tzinfo=UTC)),
    ],
)
def test_allowance_renews_at_the_next_local_midnight(moment: datetime, renews: datetime) -> None:
    assert next_local_midnight(moment) == renews


# --- database ---------------------------------------------------------------------


@requires_db
async def test_questions_are_counted_until_the_limit(db_session: AsyncSession) -> None:
    now = [WINTER_LATE]
    gate = _gate(db_session, limit=3, now=now)

    remaining = [
        (await gate.admit(account_identifier="acc-a", question=f" q{i} ")).remaining_today
        for i in range(3)
    ]

    assert remaining == [2, 1, 0]
    with pytest.raises(DailyLimitReached) as raised:
        await gate.admit(account_identifier="acc-a", question="one more")
    assert raised.value.retry_after == datetime(2026, 11, 26, 22, 0, tzinfo=UTC)
    assert await gate.remaining(account_identifier="acc-a") == 0


@requires_db
async def test_refused_questions_are_not_counted(db_session: AsyncSession) -> None:
    gate = _gate(db_session, limit=3, max_chars=5, now=[WINTER_LATE])

    for bad in ("   ", "too long question"):
        with pytest.raises((QuestionEmpty, QuestionTooLong)):
            await gate.admit(account_identifier="acc-b", question=bad)

    assert await gate.remaining(account_identifier="acc-b") == 3


@requires_db
async def test_each_account_has_its_own_allowance(db_session: AsyncSession) -> None:
    gate = _gate(db_session, limit=2, now=[WINTER_LATE])
    await gate.admit(account_identifier="acc-c", question="q")
    await gate.admit(account_identifier="acc-c", question="q")

    assert await gate.remaining(account_identifier="acc-d") == 2


@requires_db
async def test_allowance_is_full_again_on_the_next_local_day(db_session: AsyncSession) -> None:
    now = [WINTER_LATE]
    gate = _gate(db_session, limit=1, now=now)
    await gate.admit(account_identifier="acc-e", question="q")
    assert await gate.remaining(account_identifier="acc-e") == 0

    now[0] = WINTER_LATE + timedelta(hours=1)

    assert await gate.remaining(account_identifier="acc-e") == 1
    assert (await gate.admit(account_identifier="acc-e", question="q")).remaining_today == 0


@requires_db
async def test_only_counts_are_stored(db_session: AsyncSession) -> None:
    await _gate(db_session, max_chars=100, now=[WINTER_LATE]).admit(
        account_identifier="acc-f", question="marker-7f3a in the question"
    )

    rows = (await db_session.execute(select(AssistantUsage))).scalars().all()
    stored = {
        (row.account_identifier, row.day, row.count)
        for row in rows
        if row.account_identifier == "acc-f"
    }
    assert stored == {("acc-f", date(2026, 11, 26), 1)}
    assert set(AssistantUsage.__table__.columns.keys()) == {"account_identifier", "day", "count"}


@requires_db
async def test_purge_deletes_only_rows_older_than_a_week(db_session: AsyncSession) -> None:
    today = local_day(WINTER_LATE)
    db_session.add_all(
        [
            AssistantUsage(
                account_identifier="acc-old",
                day=today - timedelta(days=USAGE_KEEP_DAYS + 1),
                count=4,
            ),
            AssistantUsage(
                account_identifier="acc-edge", day=today - timedelta(days=USAGE_KEEP_DAYS), count=2
            ),
            AssistantUsage(account_identifier="acc-new", day=today, count=1),
        ]
    )
    await db_session.commit()

    purged = await purge_old_usage(db_session, now=WINTER_LATE)

    kept = {
        row.account_identifier
        for row in (await db_session.execute(select(AssistantUsage))).scalars().all()
        if row.account_identifier.startswith("acc-")
    }
    assert purged == 1
    assert {"acc-edge", "acc-new"} <= kept
    assert "acc-old" not in kept
