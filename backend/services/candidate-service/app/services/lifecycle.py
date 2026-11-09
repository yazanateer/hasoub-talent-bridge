"""The candidate lifecycle state machine: the transition table as data.

Pure: no FastAPI, no database. Callers persist the resulting state and append one
timeline entry per applied transition; a rejected transition changes nothing.
"""

import enum

from app.models.enums import LifecycleState
from app.services.errors import TransitionNotPermitted

_S = LifecycleState


class TransitionCause(enum.StrEnum):
    """Why a transition is applied, for edges that only one action may take."""

    MEETING_CANCELLED = "meeting_cancelled"


# The six permitted (from, to) transitions of candidate-registration-and-review
# (Requirement 3.2), plus the one one-on-one-scheduling adds (11.2). Placed and
# Declined appear only as targets, so they are terminal (3.6).
PERMITTED: frozenset[tuple[LifecycleState, LifecycleState]] = frozenset(
    {
        (_S.REGISTERED, _S.UNDER_REVIEW),
        (_S.UNDER_REVIEW, _S.ONE_ON_ONE_SCHEDULED),
        (_S.ONE_ON_ONE_SCHEDULED, _S.APPROVED_ACTIVE),
        (_S.APPROVED_ACTIVE, _S.PLACED),
        (_S.UNDER_REVIEW, _S.DECLINED),
        (_S.ONE_ON_ONE_SCHEDULED, _S.DECLINED),
        (_S.ONE_ON_ONE_SCHEDULED, _S.UNDER_REVIEW),
    }
)

# Edges permitted only with one of the listed causes. Back to review from a
# scheduled one-on-one happens only by cancelling the Meeting (11.2, 11.3).
CAUSE_REQUIRED: dict[tuple[LifecycleState, LifecycleState], frozenset[TransitionCause]] = {
    (_S.ONE_ON_ONE_SCHEDULED, _S.UNDER_REVIEW): frozenset({TransitionCause.MEETING_CANCELLED}),
}

TERMINAL: frozenset[LifecycleState] = frozenset(
    state for state in LifecycleState if not any(frm is state for frm, _ in PERMITTED)
)

# Reachable only through an explicit HL_Admin approve or decline action (3.5);
# CandidateService exposes no other path into these states.
ADMIN_ONLY_TARGETS: frozenset[LifecycleState] = frozenset({_S.APPROVED_ACTIVE, _S.DECLINED})


class LifecycleStateMachine:
    def can_transition(
        self, frm: LifecycleState, to: LifecycleState, *, cause: TransitionCause | None = None
    ) -> bool:
        if (frm, to) not in PERMITTED:
            return False
        required = CAUSE_REQUIRED.get((frm, to))
        return required is None or cause in required

    def transition(
        self, frm: LifecycleState, to: LifecycleState, *, cause: TransitionCause | None = None
    ) -> LifecycleState:
        """Return the resulting state, or raise TransitionNotPermitted (3.3, 11.3)."""
        if not self.can_transition(frm, to, cause=cause):
            raise TransitionNotPermitted(frm, to)
        return to
