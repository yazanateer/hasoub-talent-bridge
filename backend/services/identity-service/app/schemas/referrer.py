"""Referrer_Profile request and response schemas, one per audience (referrers-and-jobs).

``ReferrerProfileSelf`` (the Referrer) and ``ReferrerProfileAdmin`` (HL_Admin)
are separate classes, never one schema with fields blanked out.
"""

import uuid
from datetime import datetime
from typing import Annotated, Self
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints, model_validator

from app.models.enums import ApprovalState

FULL_NAME_MAX = 200
COMPANY_NAME_MAX = 200
JOB_TITLE_MAX = 150
PROFILE_URL_MAX = 2048
DECLINE_MESSAGE_MAX = 2000

_ALLOWED_SCHEMES = frozenset({"http", "https"})


def check_http_url(value: str) -> str:
    """Accept a syntactically valid http(s) URL of at most 2048 characters, unchanged.

    Deliberately not ``AnyHttpUrl``: that normalizes the value and would break
    the submit/read round trip. The original string is kept.
    """
    if len(value) > PROFILE_URL_MAX:
        raise ValueError(f"URL must be at most {PROFILE_URL_MAX} characters")
    if not value or any(ch.isspace() for ch in value):
        raise ValueError("URL must not be empty or contain whitespace")
    try:
        parts = urlsplit(value)
        _ = parts.port  # raises ValueError for an invalid port
    except ValueError as exc:
        raise ValueError("URL is not valid") from exc
    if parts.scheme.lower() not in _ALLOWED_SCHEMES:
        raise ValueError("URL must use http or https")
    if not parts.hostname:
        raise ValueError("URL must include a host")
    return value


def _empty_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


FullName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=FULL_NAME_MAX)
]
CompanyName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=COMPANY_NAME_MAX)
]
JobTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=JOB_TITLE_MAX)
]
ProfileUrl = Annotated[
    str | None,
    AfterValidator(_empty_to_none),
    AfterValidator(lambda v: None if v is None else check_http_url(v)),
]
DeclineMessage = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=DECLINE_MESSAGE_MAX)
]


class ReferrerProfileIn(BaseModel):
    """Create and update body. Unknown keys are rejected."""

    model_config = ConfigDict(extra="forbid")

    full_name: FullName
    company_name: CompanyName
    job_title: JobTitle
    profile_url: ProfileUrl = None


class ReferrerProfileSelf(BaseModel):
    """The Referrer's own view. ``decline_message`` is set only when Declined."""

    model_config = ConfigDict(from_attributes=True)

    full_name: str
    company_name: str
    job_title: str
    profile_url: str | None
    approval_state: ApprovalState
    decline_message: str | None = None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _decline_message_only_when_declined(self) -> Self:
        if self.approval_state is not ApprovalState.DECLINED:
            self.decline_message = None
        return self


class ReferrerProfileAdmin(BaseModel):
    """HL_Admin view. ``email`` is the Account's email, joined, never stored on the profile."""

    account_id: uuid.UUID
    email: str
    full_name: str
    company_name: str
    job_title: str
    profile_url: str | None
    approval_state: ApprovalState
    decline_message: str | None
    created_at: datetime
    decided_at: datetime | None
    decided_by: uuid.UUID | None


class ReferrerDeclineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: DeclineMessage
