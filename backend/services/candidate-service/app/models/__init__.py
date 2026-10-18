"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry

__all__ = ["CandidateRecord", "CandidateTimelineEntry"]
