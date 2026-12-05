"""Referral_Request status rules as data (referral-requests Requirement 3).

Pure: no FastAPI, no database, no clock. Kept separate from ``transitions.py`` so
an Application transition can never reuse a Referral_Request rule.
"""

import enum


class ReferralStatus(enum.StrEnum):
    REQUESTED = "Requested"
    SENT_TO_REFERRER = "Sent_To_Referrer"
    REFERRED = "Referred"
    DECLINED = "Declined"


class ReferralActorKind(enum.StrEnum):
    CANDIDATE = "Candidate"
    HL_ADMIN = "HL_Admin"
    REFERRER = "Referrer"


_S = ReferralStatus
_A = ReferralActorKind

TERMINAL: frozenset[ReferralStatus] = frozenset({_S.REFERRED, _S.DECLINED})
ACTIVE: frozenset[ReferralStatus] = frozenset({_S.REQUESTED, _S.SENT_TO_REFERRER})

# The Referral_Transition_Table: exactly the five permitted (from, to, actor)
# triples of Requirement 3.2. Data, not scattered conditionals (3.1). No row starts
# from a terminal status (3.3), names the same status twice (3.8) or the Candidate.
TRANSITIONS: frozenset[tuple[ReferralStatus, ReferralStatus, ReferralActorKind]] = frozenset(
    {
        (_S.REQUESTED, _S.SENT_TO_REFERRER, _A.HL_ADMIN),
        (_S.REQUESTED, _S.DECLINED, _A.HL_ADMIN),
        (_S.SENT_TO_REFERRER, _S.REFERRED, _A.REFERRER),
        (_S.SENT_TO_REFERRER, _S.DECLINED, _A.REFERRER),
        (_S.SENT_TO_REFERRER, _S.DECLINED, _A.HL_ADMIN),
    }
)


def decide(actor: ReferralActorKind, frm: ReferralStatus, to: ReferralStatus) -> bool:
    """Whether ``actor`` may move a Referral_Request from ``frm`` to ``to``.

    Total over all 4 x 4 x 3 combinations: anything not in the table is False.
    """
    return (frm, to, actor) in TRANSITIONS


def allowed_targets(actor: ReferralActorKind, frm: ReferralStatus) -> frozenset[ReferralStatus]:
    return frozenset(to for to in ReferralStatus if decide(actor, frm, to))


def role_may_target(actor: ReferralActorKind, to: ReferralStatus) -> bool:
    """Whether any row lets ``actor`` reach ``to``; checked before the current status (3.12)."""
    return any(row_to is to and row_actor is actor for _, row_to, row_actor in TRANSITIONS)
