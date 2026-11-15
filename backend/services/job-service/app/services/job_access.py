"""Pure access decisions: the referral write gate, the browsing gate and the
Referral_Count mapping. No I/O; the role and approval inputs come only from
peer contracts, never from the client (referrers-and-jobs 6.1)."""

from dataclasses import dataclass

from app.clients.candidate import LifecycleOutcome, LifecycleState, NoRecord, Unavailable
from app.schemas.common import ReferralCountRead
from app.services.errors import (
    BrowsingNotAvailable,
    DependencyUnavailable,
    ReferrerNotApproved,
)
from app.services.session import ApprovalState

APPROVED_ACTIVE = "Approved_Active"


@dataclass(frozen=True)
class Allow:
    """The gate lets the request through."""


@dataclass(frozen=True)
class StandingApproved:
    pass


@dataclass(frozen=True)
class StandingNotApproved:
    state: ApprovalState | None  # None: a Referrer with no profile


@dataclass(frozen=True)
class StandingUnavailable:
    pass


StandingOutcome = StandingApproved | StandingNotApproved | StandingUnavailable
GateResult = Allow | ReferrerNotApproved | BrowsingNotAvailable | DependencyUnavailable


def standing_outcome(state: ApprovalState | None) -> StandingOutcome:
    return StandingApproved() if state is ApprovalState.APPROVED else StandingNotApproved(state)


def referral_write_gate(outcome: StandingOutcome) -> GateResult:
    """Allow only an ``Approved`` standing; a failure fails closed (6.2, 6.3)."""
    if isinstance(outcome, StandingApproved):
        return Allow()
    if isinstance(outcome, StandingNotApproved):
        return ReferrerNotApproved()
    return DependencyUnavailable()


def browsing_gate(outcome: LifecycleOutcome) -> GateResult:
    """Allow only ``Approved_Active``; any other or unknown state, or no record, is
    forbidden; a failure fails closed (15.3, 15.4)."""
    if isinstance(outcome, LifecycleState):
        return Allow() if outcome.value == APPROVED_ACTIVE else BrowsingNotAvailable()
    if isinstance(outcome, NoRecord):
        return BrowsingNotAvailable()
    assert isinstance(outcome, Unavailable)
    return DependencyUnavailable()


def enforce(result: GateResult) -> None:
    """Raise the gate's error, or return when it allows the request."""
    if not isinstance(result, Allow):
        raise result


UNAVAILABLE_COUNT = ReferralCountRead(available=False, count=None)


def referral_count_view(value: object) -> ReferralCountRead:
    """A valid non-negative integer passes through; anything else (missing, negative,
    non-integer, a failure) is unavailable, never zero (13.2-13.4)."""
    if type(value) is int and value >= 0:
        return ReferralCountRead(available=True, count=value)
    return UNAVAILABLE_COUNT
