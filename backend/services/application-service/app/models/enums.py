"""Enumerations stored by application-service, and their column helpers.

``ApplicationStatus`` and ``ActorKind`` are defined with the transition rules
(app/services/transitions.py, a pure module) and re-exported here. Enumerated
columns are plain text guarded by named CHECK constraints (``native_enum=False``),
so adding a value later needs no ``ALTER TYPE``.
"""

import enum

from sqlalchemy import Enum

from app.services.referral_transitions import ReferralActorKind, ReferralStatus
from app.services.transitions import ActorKind, ApplicationStatus

__all__ = [
    "DEFAULT_PAGE_SIZE",
    "MAX_BATCH_IDS",
    "MAX_PAGE_SIZE",
    "SYSTEM_ACTOR_ID",
    "ActorKind",
    "ApplicationStatus",
    "PlacementStatus",
    "ReferralActorKind",
    "ReferralStatus",
    "sql_in",
    "string_enum",
]

# The reserved actor identifier for transitions the service applies itself.
SYSTEM_ACTOR_ID = "system"

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
# Upper bound on ids in one Referral_Count_Contract request (11.8).
MAX_BATCH_IDS = 100


class PlacementStatus(enum.StrEnum):
    """Outcome of the Placement_Request issued when an Application reaches Hired."""

    PENDING = "Pending"
    SUCCEEDED = "Succeeded"
    CONFLICT = "Conflict"


def sql_in(kind: type[enum.StrEnum]) -> str:
    """``'A', 'B'`` for a CHECK ... IN (...) constraint."""
    return ", ".join(f"'{member.value}'" for member in kind)


def string_enum[E: enum.StrEnum](kind: type[E], length: int) -> Enum:
    """A text column holding the enum's values; the CHECK constraint is declared by name."""
    return Enum(
        kind,
        native_enum=False,
        length=length,
        create_constraint=False,
        values_callable=lambda e: [m.value for m in e],
    )
