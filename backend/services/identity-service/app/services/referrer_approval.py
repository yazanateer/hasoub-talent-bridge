"""The Referrer Approval_State machine as data (referrers-and-jobs Requirement 3).

Pure: no FastAPI, no database. ``Approved`` and ``Declined`` never appear as a
source state, so both are terminal.
"""

import enum
from collections.abc import Mapping
from types import MappingProxyType

from app.models.enums import ApprovalState
from app.services.errors import ApprovalTransitionNotPermitted


class ApprovalAction(enum.StrEnum):
    APPROVE = "approve"
    DECLINE = "decline"


APPROVAL_TRANSITIONS: Mapping[tuple[ApprovalState, ApprovalAction], ApprovalState] = (
    MappingProxyType(
        {
            (ApprovalState.PENDING_APPROVAL, ApprovalAction.APPROVE): ApprovalState.APPROVED,
            (ApprovalState.PENDING_APPROVAL, ApprovalAction.DECLINE): ApprovalState.DECLINED,
        }
    )
)

# A Referrer may edit their own profile only while it awaits a decision.
EDITABLE_STATES: frozenset[ApprovalState] = frozenset({ApprovalState.PENDING_APPROVAL})


def next_state(current: ApprovalState, action: ApprovalAction) -> ApprovalState:
    """Return the resulting state, or raise ApprovalTransitionNotPermitted(current)."""
    try:
        return APPROVAL_TRANSITIONS[(current, action)]
    except KeyError:
        raise ApprovalTransitionNotPermitted(current.value) from None


def is_editable(state: ApprovalState) -> bool:
    return state in EDITABLE_STATES
