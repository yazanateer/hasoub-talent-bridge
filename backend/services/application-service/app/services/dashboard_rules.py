"""Pure rules of the admin dashboard (admin-dashboard-and-analytics 2.1, 2.5, 2.7).

No database and no clock of its own: callers pass ``now``, so the rule and the
number of days shown can never disagree.
"""

from datetime import datetime

from app.models.enums import ApplicationStatus

# The statuses the stalled-application rule watches. Stale, Hired, Rejected,
# Withdrawn and Declined_By_Candidate are never listed (2.7); Interested has
# not been submitted yet, so there is nothing to chase.
STALLED_STATUSES: frozenset[ApplicationStatus] = frozenset(
    {ApplicationStatus.SUBMITTED, ApplicationStatus.INTERVIEWING, ApplicationStatus.OFFER}
)

SECONDS_PER_DAY = 86_400


def whole_days(since: datetime, now: datetime) -> int:
    """Whole days from ``since`` to ``now``, rounded down; never negative."""
    seconds = (now - since).total_seconds()
    return max(0, int(seconds // SECONDS_PER_DAY))


def stalled_days(
    status: ApplicationStatus, status_changed_at: datetime, now: datetime, threshold_days: int
) -> int | None:
    """Days without a status change when the application needs attention, else None."""
    if status not in STALLED_STATUSES:
        return None
    days = whole_days(status_changed_at, now)
    return days if days >= threshold_days else None
