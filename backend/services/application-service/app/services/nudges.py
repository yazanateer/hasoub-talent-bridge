"""Nudge threshold math (applications-external-flow 8.1, 8.2, 8.12, 9.1).

Pure and deterministic: no database, no clock, no FastAPI.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Thresholds:
    email_after: timedelta
    attention_after: timedelta
    stale_after: timedelta


@dataclass(frozen=True)
class DueActions:
    email: bool
    attention: bool
    stale: bool


def validate_thresholds(email_days: int, attention_days: int, stale_days: int) -> Thresholds:
    """Positive integers in strictly ascending order, or ValueError (8.12)."""
    values = (email_days, attention_days, stale_days)
    if any(isinstance(v, bool) or not isinstance(v, int) for v in values):
        raise ValueError("Nudge thresholds must be integers")
    if not 0 < email_days < attention_days < stale_days:
        raise ValueError(
            "Nudge thresholds must be positive and strictly ascending: "
            "NUDGE_EMAIL_AFTER_DAYS < NUDGE_ATTENTION_AFTER_DAYS < STALE_AFTER_DAYS"
        )
    return Thresholds(
        email_after=timedelta(days=email_days),
        attention_after=timedelta(days=attention_days),
        stale_after=timedelta(days=stale_days),
    )


def due_actions(now: datetime, cycle_started_at: datetime, t: Thresholds) -> DueActions:
    """Which threshold actions have elapsed for a Nudge_Cycle started at ``cycle_started_at``."""
    elapsed = now - cycle_started_at
    return DueActions(
        email=elapsed >= t.email_after,
        attention=elapsed >= t.attention_after,
        stale=elapsed >= t.stale_after,
    )
