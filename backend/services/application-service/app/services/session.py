"""The authenticated caller, as application-service sees it.

``Role`` mirrors the three values of identity-service's published contract; roles
are never stored here and never taken from a request body or query (12.10).
"""

import enum
import uuid
from dataclasses import dataclass

from app.models.enums import SYSTEM_ACTOR_ID
from app.services.transitions import ActorKind


class Role(enum.StrEnum):
    HL_ADMIN = "HL_Admin"
    CANDIDATE = "Candidate"
    REFERRER = "Referrer"


@dataclass(frozen=True)
class Session:
    account_id: uuid.UUID
    role: Role


@dataclass(frozen=True)
class Actor:
    """Who applies a transition: recorded on the Application_Timeline entry."""

    id: str
    kind: ActorKind

    @classmethod
    def candidate(cls, session: Session) -> "Actor":
        return cls(id=str(session.account_id), kind=ActorKind.CANDIDATE)

    @classmethod
    def admin(cls, session: Session) -> "Actor":
        return cls(id=str(session.account_id), kind=ActorKind.HL_ADMIN)

    @classmethod
    def system(cls) -> "Actor":
        return cls(id=SYSTEM_ACTOR_ID, kind=ActorKind.SYSTEM)
