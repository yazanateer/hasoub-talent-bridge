"""Enums and shared column types of the matching tables (matching-and-scoring)."""

import enum

from sqlalchemy import Enum

# Width of every stored embedding. The pgvector columns are created with this
# dimension by the ``0004_matching`` migration, so changing it needs a new
# migration; the EMBEDDING_DIMENSION setting must equal it.
EMBEDDING_COLUMN_DIMENSION = 1024


class Band(enum.StrEnum):
    """Sort-order label of a Suitability_Score (Requirement 1.2); never a gate."""

    RECOMMENDED = "Recommended"
    POSSIBLE_FIT = "Possible_Fit"
    STRETCH = "Stretch"


class MatchTaskKind(enum.StrEnum):
    """What a queued recompute targets (Requirement 7)."""

    CANDIDATE_CHANGED = "candidate_changed"
    JOB_CHANGED = "job_changed"
    PAIR = "pair"
    RECONCILE = "reconcile"
    # Re-delivery of an override timeline event candidate-service did not accept.
    TIMELINE_RETRY = "timeline_retry"
    # Rebuild Community_Insights after match recomputes (skill-gap-insights 6.2).
    # Last, so the order matches the 0006 revision's ADD VALUE.
    INSIGHTS_REFRESH = "insights_refresh"


class MatchTaskStatus(enum.StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


def _values(members: type[enum.Enum]) -> list[str]:
    return [str(member.value) for member in members]


# One native enum type shared by match_result.band and override_log.band.
band_enum = Enum(Band, name="match_band", values_callable=_values)
match_task_kind_enum = Enum(MatchTaskKind, name="match_task_kind", values_callable=_values)
match_task_status_enum = Enum(MatchTaskStatus, name="match_task_status", values_callable=_values)
