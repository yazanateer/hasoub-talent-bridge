from app.models.enums import TimelineEventType as E
from app.services.timeline_visibility import CANDIDATE_VISIBLE_EVENT_TYPES, is_candidate_visible


def test_admin_events_are_withheld() -> None:
    for hidden in (
        E.NOTE_CREATED,
        E.NOTE_EDITED,
        E.NOTE_DELETED,
        E.DELETION_ERASING,
        E.DELETION_COMPLETED,
        E.DELETION_COMPLETED_PENDING_DOWNSTREAM,
    ):
        assert not is_candidate_visible(hidden)


def test_own_deletion_request_events_are_visible() -> None:
    assert is_candidate_visible(E.DELETION_REQUESTED)
    assert is_candidate_visible(E.DELETION_CANCELLED)


def test_unknown_event_types_are_denied_by_default() -> None:
    assert not is_candidate_visible("some_future_event")
    assert all(isinstance(t, E) for t in CANDIDATE_VISIBLE_EVENT_TYPES)


def test_scheduling_events_reach_the_candidate() -> None:
    # one-on-one-scheduling 12.10: a Candidate's own timeline includes its scheduling
    # entries; TimelineEntrySelf carries no detail or actor, so no Internal_Content.
    for shown in (
        E.SLOT_PROPOSED,
        E.PROPOSAL_WITHDRAWN,
        E.SLOT_ACCEPTED,
        E.COUNTER_PROPOSED,
        E.COUNTER_ACCEPTED,
        E.COUNTER_REJECTED,
        E.RESCHEDULE_REQUESTED,
        E.MEETING_RESCHEDULED,
        E.MEETING_CANCELLED,
        E.MEETING_OUTCOME_RECORDED,
    ):
        assert is_candidate_visible(shown)
