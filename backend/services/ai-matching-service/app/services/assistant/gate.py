"""QuestionGate: the length and daily-limit checks before any model call.

A Question is trimmed, refused when empty or longer than the limit (5.4), and
counted against the asker's allowance for the local day (5.2). Counting happens
before the model is called, so a failed model call still uses the allowance: the
limit protects cost, not convenience. Past the limit the Question is refused with
the time the allowance renews (5.3). Only counts are stored (6.4).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assistant_usage import AssistantUsage

LOCAL_TZ = ZoneInfo("Asia/Jerusalem")
# Usage rows are kept this many days, then deleted by the reconciler.
USAGE_KEEP_DAYS = 7


class QuestionRejected(Exception):
    """Base of the gate's refusals; the API maps each subclass to an error code."""


class QuestionEmpty(QuestionRejected):
    pass


class QuestionTooLong(QuestionRejected):
    def __init__(self, max_chars: int) -> None:
        super().__init__(f"A Question may have at most {max_chars} characters.")
        self.max_chars = max_chars


class DailyLimitReached(QuestionRejected):
    def __init__(self, retry_after: datetime) -> None:
        super().__init__("The daily Question limit is reached.")
        self.retry_after = retry_after


def local_day(moment: datetime) -> date:
    """The calendar day in the Platform's local time."""
    return moment.astimezone(LOCAL_TZ).date()


def next_local_midnight(moment: datetime) -> datetime:
    """When the allowance renews: the next local midnight, as a UTC instant."""
    tomorrow = local_day(moment) + timedelta(days=1)
    return datetime.combine(tomorrow, time.min, tzinfo=LOCAL_TZ).astimezone(UTC)


@dataclass(frozen=True)
class Admission:
    question: str
    remaining_today: int


class QuestionGate:
    def __init__(
        self,
        db: AsyncSession,
        *,
        daily_limit: int,
        max_chars: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._db = db
        self._daily_limit = daily_limit
        self._max_chars = max_chars
        self._clock = clock

    def check_text(self, question: str) -> str:
        """The trimmed Question, or a refusal for an empty or too long one."""
        text = question.strip()
        if not text:
            raise QuestionEmpty("A Question must not be empty.")
        if len(text) > self._max_chars:
            raise QuestionTooLong(self._max_chars)
        return text

    async def admit(self, *, account_identifier: str, question: str) -> Admission:
        """Check the text, then count it; refuse past the daily limit.

        One statement increments the day's count only while it is under the limit,
        so two simultaneous Questions can never both take the last place.
        """
        text = self.check_text(question)
        now = self._clock()
        day = local_day(now)
        statement = (
            insert(AssistantUsage)
            .values(account_identifier=account_identifier, day=day, count=1)
            .on_conflict_do_update(
                index_elements=[AssistantUsage.account_identifier, AssistantUsage.day],
                set_={"count": AssistantUsage.count + 1},
                where=AssistantUsage.count < self._daily_limit,
            )
            .returning(AssistantUsage.count)
        )
        used = (await self._db.execute(statement)).scalar_one_or_none()
        await self._db.commit()
        if used is None:
            raise DailyLimitReached(next_local_midnight(now))
        return Admission(question=text, remaining_today=max(self._daily_limit - used, 0))

    async def remaining(self, *, account_identifier: str) -> int:
        """Questions the account may still ask today."""
        used = (
            await self._db.execute(
                select(AssistantUsage.count).where(
                    AssistantUsage.account_identifier == account_identifier,
                    AssistantUsage.day == local_day(self._clock()),
                )
            )
        ).scalar_one_or_none()
        return max(self._daily_limit - (used or 0), 0)


async def purge_old_usage(db: AsyncSession, *, now: datetime) -> int:
    """Delete usage rows older than USAGE_KEEP_DAYS local days; returns the count."""
    cutoff = local_day(now) - timedelta(days=USAGE_KEEP_DAYS)
    result = await db.execute(delete(AssistantUsage).where(AssistantUsage.day < cutoff))
    await db.commit()
    return int(getattr(result, "rowcount", 0) or 0)
