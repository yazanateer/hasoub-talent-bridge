"""The Job_Transition_Table as data (referrers-and-jobs Requirement 8). Pure.

``Closed`` never appears as a source status, so it is terminal. The SYSTEM actor
may apply only the two edges into ``Closed``, and only with reason ``Expired``
(the expiry sweep); no API endpoint acts as SYSTEM.
"""

import enum
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from app.models.enums import JobReason, JobStatus
from app.services.errors import TransitionNotPermitted


class ActorKind(enum.StrEnum):
    HL_ADMIN = "hl_admin"
    REFERRER_OWNER = "referrer_owner"
    SYSTEM = "system"


@dataclass(frozen=True)
class TransitionRule:
    reason: JobReason
    actors: frozenset[ActorKind]


_PEOPLE = frozenset({ActorKind.HL_ADMIN, ActorKind.REFERRER_OWNER})

JOB_TRANSITIONS: Mapping[tuple[JobStatus, JobStatus], TransitionRule] = MappingProxyType(
    {
        (JobStatus.OPEN, JobStatus.PAUSED): TransitionRule(JobReason.PAUSED, _PEOPLE),
        (JobStatus.PAUSED, JobStatus.OPEN): TransitionRule(JobReason.RESUMED, _PEOPLE),
        (JobStatus.OPEN, JobStatus.CLOSED): TransitionRule(JobReason.CLOSED, _PEOPLE),
        (JobStatus.PAUSED, JobStatus.CLOSED): TransitionRule(JobReason.CLOSED, _PEOPLE),
    }
)

EXPIRY_REASON = JobReason.EXPIRED
# The edges the SYSTEM actor may apply, each with reason Expired.
_SYSTEM_EDGES = frozenset(
    {(JobStatus.OPEN, JobStatus.CLOSED), (JobStatus.PAUSED, JobStatus.CLOSED)}
)


def decide(status: JobStatus, target: JobStatus, actor: ActorKind) -> TransitionRule:
    """Return the rule for (status -> target) by ``actor``, or raise
    TransitionNotPermitted(current_status=status)."""
    if actor is ActorKind.SYSTEM:
        if (status, target) in _SYSTEM_EDGES:
            return TransitionRule(EXPIRY_REASON, frozenset({ActorKind.SYSTEM}))
        raise TransitionNotPermitted(status.value)
    rule = JOB_TRANSITIONS.get((status, target))
    if rule is None or actor not in rule.actors:
        raise TransitionNotPermitted(status.value)
    return rule


def allowed_targets(status: JobStatus, actor: ActorKind) -> tuple[JobStatus, ...]:
    """Exactly the targets for which ``decide`` succeeds, in enum order."""
    targets: list[JobStatus] = []
    for target in JobStatus:
        try:
            decide(status, target, actor)
        except TransitionNotPermitted:
            continue
        targets.append(target)
    return tuple(targets)
