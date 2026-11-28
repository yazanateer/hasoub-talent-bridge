"""Pure rules of the daily Alert_Run (job-alerts design "job_alert_rules").

No database, no clock of its own and no peer call: every input is passed in, so
the day boundary, the run time, the job limit and eligibility are tested alone.
"""

from collections.abc import Sequence
from datetime import date, datetime, time
from typing import Protocol
from zoneinfo import ZoneInfo

from app.models.candidate_snapshot import CandidateSnapshot
from app.services.matching import APPROVED_ACTIVE


class ScoredJob(Protocol):
    """Anything listed in a Job_Alert: a job id and its Match score."""

    @property
    def job_id(self) -> str: ...

    @property
    def score(self) -> float: ...


def _require_aware(now: datetime) -> None:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")


def business_date(now: datetime, tz: ZoneInfo) -> date:
    """The day ``now`` falls on in the Business_Day_Timezone (2.1)."""
    _require_aware(now)
    return now.astimezone(tz).date()


def run_is_due(now: datetime, tz: ZoneInfo, run_time: time, finished: bool) -> bool:
    """True at or after the local run time, until that day's run has finished (2.4).

    Local wall-clock time, so the run stays at 09:00 on both sides of a daylight
    saving change. Started late (the platform was down at 09:00), it is still due
    for the rest of that day (2.6).
    """
    _require_aware(now)
    if finished:
        return False
    return now.astimezone(tz).time() >= run_time


def choose_jobs[J: ScoredJob](items: Sequence[J], limit: int) -> tuple[list[J], int]:
    """The ``limit`` highest-scored jobs, and how many more there are (2.2, 2.5).

    Highest score first; equal scores by job id, so a repeated run lists the same
    jobs in the same order.
    """
    if limit < 1:
        raise ValueError("limit must be at least 1")
    ordered = sorted(items, key=lambda item: (-item.score, item.job_id))
    return ordered[:limit], max(len(ordered) - limit, 0)


def is_eligible(snapshot: CandidateSnapshot) -> bool:
    """Approved_Active with Confirmed_CV_Facts (glossary Eligible_Candidate, 1.6).

    Stricter than the snapshot's own ``eligible`` flag, which also holds for
    Registered, Under_Review, One_on_One_Scheduled and Placed records with
    confirmed facts. A verified email is the third condition; it is checked when
    the contact is read, since the snapshot holds no contact field.
    """
    return (
        snapshot.lifecycle_state == APPROVED_ACTIVE
        and snapshot.eligible
        and snapshot.facts_version_id is not None
    )
