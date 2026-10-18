import uuid
from dataclasses import dataclass

from app.models.enums import Role


@dataclass(frozen=True)
class Session:
    """The authenticated caller, carried through the service layer for authorization."""

    account_id: uuid.UUID
    role: Role

    @property
    def is_admin(self) -> bool:
        return self.role is Role.HL_ADMIN
