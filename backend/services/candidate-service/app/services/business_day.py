"""The business day and month (admin-dashboard-and-analytics 3.1, 6.3).

Pure functions over ``zoneinfo``: "today" is a calendar day in the
Business_Day_Timezone, so its UTC window is 23 or 25 hours long on the days the
clocks change, which a fixed UTC offset would get wrong.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def day_window(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """The UTC instants ``[start, end)`` of a calendar day in ``tz``."""
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
    return start.astimezone(UTC), end.astimezone(UTC)


def local_date(instant: datetime, tz: ZoneInfo) -> date:
    """The calendar date of an aware instant in ``tz``."""
    return instant.astimezone(tz).date()


def today_window(now: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """The UTC window of the business day containing ``now``."""
    return day_window(local_date(now, tz), tz)


def month_of(instant: datetime, tz: ZoneInfo) -> str:
    """``YYYY-MM`` of an aware instant in ``tz``."""
    local = instant.astimezone(tz)
    return f"{local.year:04d}-{local.month:02d}"


def months_between(start: date, end: date) -> list[str]:
    """Every ``YYYY-MM`` from ``start`` to ``end`` inclusive, in order."""
    months: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months
