import pytest

from app.models.enums import LifecycleState
from app.services.errors import TransitionNotPermitted
from app.services.lifecycle import (
    ADMIN_ONLY_TARGETS,
    PERMITTED,
    TERMINAL,
    LifecycleStateMachine,
    TransitionCause,
)

_S = LifecycleState

# The six edges of candidate-registration-and-review plus the one
# one-on-one-scheduling adds (11.2, 11.6).
EXPECTED = {
    (_S.REGISTERED, _S.UNDER_REVIEW),
    (_S.UNDER_REVIEW, _S.ONE_ON_ONE_SCHEDULED),
    (_S.ONE_ON_ONE_SCHEDULED, _S.APPROVED_ACTIVE),
    (_S.APPROVED_ACTIVE, _S.PLACED),
    (_S.UNDER_REVIEW, _S.DECLINED),
    (_S.ONE_ON_ONE_SCHEDULED, _S.DECLINED),
    (_S.ONE_ON_ONE_SCHEDULED, _S.UNDER_REVIEW),
}


def test_permitted_set_is_exactly_the_seven_transitions() -> None:
    assert set(PERMITTED) == EXPECTED
    assert {_S.PLACED, _S.DECLINED} == TERMINAL
    assert {_S.APPROVED_ACTIVE, _S.DECLINED} == ADMIN_ONLY_TARGETS


def test_back_to_review_needs_the_meeting_cancelled_cause() -> None:
    machine = LifecycleStateMachine()

    with pytest.raises(TransitionNotPermitted):
        machine.transition(_S.ONE_ON_ONE_SCHEDULED, _S.UNDER_REVIEW)

    assert (
        machine.transition(
            _S.ONE_ON_ONE_SCHEDULED, _S.UNDER_REVIEW, cause=TransitionCause.MEETING_CANCELLED
        )
        is _S.UNDER_REVIEW
    )
    # A cause never opens an edge that is not in the table.
    with pytest.raises(TransitionNotPermitted):
        machine.transition(_S.DECLINED, _S.UNDER_REVIEW, cause=TransitionCause.MEETING_CANCELLED)
