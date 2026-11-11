import enum
from dataclasses import dataclass


class Role(enum.StrEnum):
    """The three role values of identity-service's published contract.

    identity-service owns the role definitions; this mirrors the contract values
    so ai-matching-service can authorize. Roles are never stored here.
    """

    HL_ADMIN = "HL_Admin"
    CANDIDATE = "Candidate"
    REFERRER = "Referrer"


@dataclass(frozen=True)
class Session:
    """The authenticated caller, resolved through identity-service per request."""

    account_identifier: str
    role: Role

    @property
    def is_admin(self) -> bool:
        return self.role is Role.HL_ADMIN
