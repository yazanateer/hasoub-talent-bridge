"""Pins which lifecycle states let HL propose a one-on-one time.

The public job board's frontend ``nextStep`` (public-job-board-cv-match, 9.2) maps lifecycle
states onto "book the one-on-one" and "wait" using this rule. If the rule changes, this test
fails so that the frontend mapping is revisited.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models.enums import LifecycleState, MeetingStatus
from app.services.errors import SchedulingConflict
from app.services.scheduling_rules import (
    MeetingView,
    ProposeEffects,
    RecordView,
    decide_propose,
)
from app.services.slots import SlotValue

_S = LifecycleState

NOW = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)

# Only a record under review can be given a fresh proposal ("book the one-on-one").
PROPOSABLE_WITHOUT_MEETING = {_S.UNDER_REVIEW}
# A scheduled record already has a Meeting; a new proposal is a reschedule ("wait").
SCHEDULED_WITH_MEETING = {_S.ONE_ON_ONE_SCHEDULED}


def _propose(state: LifecycleState, meeting: MeetingView | None) -> ProposeEffects:
    slots = [
        SlotValue(start=NOW + timedelta(days=2), duration_minutes=30),
        SlotValue(start=NOW + timedelta(days=3), duration_minutes=30),
    ]
    return decide_propose(
        RecordView(id=uuid.uuid4(), lifecycle_state=state),
        None,
        meeting,
        now=NOW,
        slots=slots,
        format_kind="video",
        format_detail="https://meet.example.com/room",
        admin_id="admin-1",
        new_request_id=uuid.uuid4(),
    )


def _live_meeting() -> MeetingView:
    return MeetingView(
        id=uuid.uuid4(),
        status=MeetingStatus.CONFIRMED,
        start=NOW + timedelta(days=5),
        duration_minutes=30,
        owner_admin_id="admin-1",
        request_id=uuid.uuid4(),
        has_outcome=False,
        ics_sequence=0,
    )


@pytest.mark.parametrize("state", list(LifecycleState))
def test_fresh_proposal_is_accepted_only_for_the_pinned_states(state: LifecycleState) -> None:
    if state in PROPOSABLE_WITHOUT_MEETING:
        _propose(state, None)
        return
    with pytest.raises(SchedulingConflict):
        _propose(state, None)


@pytest.mark.parametrize("state", list(LifecycleState))
def test_proposal_with_a_live_meeting_is_a_reschedule_only_when_scheduled(
    state: LifecycleState,
) -> None:
    if state in SCHEDULED_WITH_MEETING:
        effects = _propose(state, _live_meeting())
        assert effects.replaces_meeting_id is not None
        return
    with pytest.raises(SchedulingConflict):
        _propose(state, _live_meeting())
