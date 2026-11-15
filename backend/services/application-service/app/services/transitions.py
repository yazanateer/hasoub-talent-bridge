"""Application status rules as data (applications-external-flow Requirement 3).

Pure: no FastAPI, no database. ``SELF_REPORT`` is the Application_Transition_Table;
``SYSTEM_RULES`` holds the one transition only the System_Actor may apply. An
HL_Admin Override permits any target other than ``Stale`` and the current status.
"""

import enum


class ApplicationStatus(enum.StrEnum):
    INTERESTED = "Interested"
    SUBMITTED = "Submitted"
    INTERVIEWING = "Interviewing"
    OFFER = "Offer"
    HIRED = "Hired"
    REJECTED = "Rejected"
    WITHDRAWN = "Withdrawn"
    DECLINED_BY_CANDIDATE = "Declined_By_Candidate"
    STALE = "Stale"


class ActorKind(enum.StrEnum):
    CANDIDATE = "Candidate"
    HL_ADMIN = "HL_Admin"
    SYSTEM = "System"


_S = ApplicationStatus

TERMINAL: frozenset[ApplicationStatus] = frozenset(
    {_S.HIRED, _S.REJECTED, _S.WITHDRAWN, _S.DECLINED_BY_CANDIDATE}
)
ACTIVE: frozenset[ApplicationStatus] = frozenset(
    {_S.INTERESTED, _S.SUBMITTED, _S.INTERVIEWING, _S.OFFER}
)
# Entering one of these sets the Submission_Marker when it is not set (3.9).
SUBMISSION_STATUSES: frozenset[ApplicationStatus] = frozenset(
    {_S.SUBMITTED, _S.INTERVIEWING, _S.OFFER, _S.HIRED}
)

# The 16 Candidate-initiated (from, to) pairs of Requirement 3.3.
SELF_REPORT: frozenset[tuple[ApplicationStatus, ApplicationStatus]] = frozenset(
    {
        (_S.INTERESTED, _S.SUBMITTED),
        (_S.INTERESTED, _S.WITHDRAWN),
        (_S.SUBMITTED, _S.INTERVIEWING),
        (_S.SUBMITTED, _S.REJECTED),
        (_S.SUBMITTED, _S.WITHDRAWN),
        (_S.INTERVIEWING, _S.OFFER),
        (_S.INTERVIEWING, _S.REJECTED),
        (_S.INTERVIEWING, _S.WITHDRAWN),
        (_S.OFFER, _S.HIRED),
        (_S.OFFER, _S.DECLINED_BY_CANDIDATE),
        (_S.OFFER, _S.WITHDRAWN),
        (_S.STALE, _S.SUBMITTED),
        (_S.STALE, _S.INTERVIEWING),
        (_S.STALE, _S.OFFER),
        (_S.STALE, _S.REJECTED),
        (_S.STALE, _S.WITHDRAWN),
    }
)

# Only the System_Actor may move Submitted to Stale (3.4).
SYSTEM_RULES: frozenset[tuple[ApplicationStatus, ApplicationStatus]] = frozenset(
    {(_S.SUBMITTED, _S.STALE)}
)


def decide(actor: ActorKind, frm: ApplicationStatus, to: ApplicationStatus) -> bool:
    """Whether ``actor`` may move an Application from ``frm`` to ``to``.

    Same-status requests are idempotent no-ops handled by the caller; here they
    are simply not a permitted transition.
    """
    if actor is ActorKind.CANDIDATE:
        return (frm, to) in SELF_REPORT
    if actor is ActorKind.SYSTEM:
        return (frm, to) in SYSTEM_RULES
    return to is not _S.STALE and to is not frm


def allowed_targets(actor: ActorKind, frm: ApplicationStatus) -> frozenset[ApplicationStatus]:
    return frozenset(to for to in ApplicationStatus if decide(actor, frm, to))
