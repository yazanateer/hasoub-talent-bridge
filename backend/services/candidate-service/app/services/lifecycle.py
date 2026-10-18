"""The candidate lifecycle state machine: the transition table as data.

Pure: no FastAPI, no database. Callers persist the resulting state and append one
timeline entry per applied transition; a rejected transition changes nothing.
"""

from app.models.enums import LifecycleState
from app.services.errors import TransitionNotPermitted

_S = LifecycleState

# The six permitted (from, to) transitions (Requirement 3.2). Placed and Declined
# appear only as targets, so they are terminal (3.6).
PERMITTED: frozenset[tuple[LifecycleState, LifecycleState]] = frozenset(
    {
        (_S.REGISTERED, _S.UNDER_REVIEW),
        (_S.UNDER_REVIEW, _S.ONE_ON_ONE_SCHEDULED),
        (_S.ONE_ON_ONE_SCHEDULED, _S.APPROVED_ACTIVE),
        (_S.APPROVED_ACTIVE, _S.PLACED),
        (_S.UNDER_REVIEW, _S.DECLINED),
        (_S.ONE_ON_ONE_SCHEDULED, _S.DECLINED),
    }
)

TERMINAL: frozenset[LifecycleState] = frozenset(
    state for state in LifecycleState if not any(frm is state for frm, _ in PERMITTED)
)

# Reachable only through an explicit HL_Admin approve or decline action (3.5);
# CandidateService exposes no other path into these states.
ADMIN_ONLY_TARGETS: frozenset[LifecycleState] = frozenset({_S.APPROVED_ACTIVE, _S.DECLINED})


class LifecycleStateMachine:
    def can_transition(self, frm: LifecycleState, to: LifecycleState) -> bool:
        return (frm, to) in PERMITTED

    def transition(self, frm: LifecycleState, to: LifecycleState) -> LifecycleState:
        """Return the resulting state, or raise TransitionNotPermitted (3.3)."""
        if not self.can_transition(frm, to):
            raise TransitionNotPermitted(frm, to)
        return to
