"""Which Candidate_Timeline entries a Candidate may see: a default-deny allow-list.

An event type is invisible to Candidates until it is deliberately added here
(candidate-file-and-admin-notes 4.4 to 4.6). Note events, audit activity and the
administrative deletion steps stay off the list; only the Candidate's own
deletion request and cancellation are on it (4.5). The scheduling events are on it
because one-on-one-scheduling 12.10 returns them to the Candidate; a Candidate
entry carries no ``detail`` or actor, so no Internal_Content goes with them.
"""

from collections.abc import Iterable

from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import TimelineEventType

_E = TimelineEventType

CANDIDATE_VISIBLE_EVENT_TYPES: frozenset[TimelineEventType] = frozenset(
    {
        _E.REGISTERED,
        _E.REREGISTERED,
        _E.MOVED_TO_REVIEW,
        _E.SCHEDULED_ONE_ON_ONE,
        _E.APPROVED,
        _E.DECLINED,
        _E.PLACED,
        _E.CV_UPLOADED,
        _E.CV_REUPLOADED,
        _E.CV_PARSING,
        _E.CV_PARSED,
        _E.CV_PARSE_FAILED,
        _E.CV_CONFIRMED,
        _E.SLOT_PROPOSED,
        _E.PROPOSAL_WITHDRAWN,
        _E.SLOT_ACCEPTED,
        _E.COUNTER_PROPOSED,
        _E.COUNTER_ACCEPTED,
        _E.COUNTER_REJECTED,
        _E.RESCHEDULE_REQUESTED,
        _E.MEETING_RESCHEDULED,
        _E.MEETING_CANCELLED,
        _E.MEETING_OUTCOME_RECORDED,
        _E.DELETION_REQUESTED,
        _E.DELETION_CANCELLED,
        # threads 12.5: returned with only type, Thread id, Author_Label and time.
        _E.THREAD_STARTED,
        _E.THREAD_MESSAGE_POSTED,
    }
)


def is_candidate_visible(event_type: str) -> bool:
    return event_type in CANDIDATE_VISIBLE_EVENT_TYPES


def candidate_visible(entries: Iterable[CandidateTimelineEntry]) -> list[CandidateTimelineEntry]:
    """The entries a Candidate may see, in their original order."""
    return [entry for entry in entries if is_candidate_visible(entry.event_type)]
