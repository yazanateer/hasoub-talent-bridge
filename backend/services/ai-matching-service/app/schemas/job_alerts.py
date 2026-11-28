"""Job-alert shapes (job-alerts design "Data Models").

Separate self and admin shapes (structure.md). None carries an email, a name or
another account's identifier.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class JobAlertSettingSelf(BaseModel):
    """A Candidate's own Alert_Setting (4.1)."""

    enabled: bool


class JobAlertSettingIn(BaseModel):
    """The Candidate's change. Strict: "yes" or 1 is not a choice."""

    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool


class JobAlertSettingAdmin(BaseModel):
    """What an HL_Admin sees on a Candidate's record (6.1); read only (6.2)."""

    enabled: bool
    last_sent_at: datetime | None


class StopIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Bounded so a huge body is a validation error; verification turns away
    # anything longer than a real token anyway.
    token: str = Field(max_length=4096)


class StopOut(BaseModel):
    """The same two bodies for every link: nothing about any account (4.5)."""

    result: Literal["stopped", "invalid"]
