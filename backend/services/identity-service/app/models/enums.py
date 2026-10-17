import enum
from collections.abc import Mapping
from types import MappingProxyType


class Role(enum.StrEnum):
    HL_ADMIN = "HL_Admin"
    CANDIDATE = "Candidate"
    REFERRER = "Referrer"


class AccountState(enum.StrEnum):
    UNVERIFIED = "Unverified"
    ACTIVE = "Active"
    DISABLED = "Disabled"


# Role -> auth-provider group identifier. The local provider uses the identity
# mapping; a group-based provider (Cognito) swaps only this mapping, never the
# Role definitions or authorization logic.
ROLE_GROUP_MAP: Mapping[Role, str] = MappingProxyType({role: role.value for role in Role})
