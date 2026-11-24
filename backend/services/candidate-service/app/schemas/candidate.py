import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter

from app.models.enums import LifecycleState

# Syntactic email check (local@domain.tld, no whitespace). Deliverability is not
# checked; identity-service owns the account email.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# International format: digits with an optional leading plus sign (Requirement 1.2).
_PHONE_RE = re.compile(r"^\+?\d+$")
_URL = TypeAdapter(HttpUrl)


def _non_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be empty")
    return value


def _email(value: str) -> str:
    value = value.strip()
    if not _EMAIL_RE.match(value):
        raise ValueError("must be a valid email address")
    return value


def _phone(value: str) -> str:
    value = value.strip()
    if not _PHONE_RE.match(value):
        raise ValueError("must contain only digits with an optional leading '+'")
    return value


def _url(value: str) -> str:
    _URL.validate_python(value)
    return value


# Length bounds apply after trimming, so the AfterValidator runs before max_length.
FullName = Annotated[str, AfterValidator(_non_blank), Field(max_length=200)]
ContactEmail = Annotated[str, AfterValidator(_email), Field(max_length=254)]
PhoneNumber = Annotated[str, AfterValidator(_phone), Field(min_length=7, max_length=20)]
Location = Annotated[str, AfterValidator(_non_blank), Field(max_length=100)]
YearsExperience = Annotated[int, Field(ge=0, le=60, strict=True)]
ListEntry = Annotated[str, Field(max_length=60)]
ProfileUrl = Annotated[str, Field(max_length=2048), AfterValidator(_url)]
DeclineMessage = Annotated[str, AfterValidator(_non_blank), Field(max_length=2000)]


class CandidateProfileIn(BaseModel):
    """Registration and profile-update body (Requirements 1.2, 1.3)."""

    full_name: FullName
    contact_email: ContactEmail
    phone_number: PhoneNumber
    location: Location
    years_experience: YearsExperience
    desired_title: Annotated[str, Field(max_length=150)] | None = None
    key_skills: Annotated[list[ListEntry], Field(max_length=50)] | None = None
    preferred_languages: Annotated[list[ListEntry], Field(max_length=20)] | None = None
    profile_url: ProfileUrl | None = None
    summary: Annotated[str, Field(max_length=2000)] | None = None


class DeclineIn(BaseModel):
    """Admin decline body; the message is candidate-visible (Requirement 6.4)."""

    message: DeclineMessage


class _CandidateRecordBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lifecycle_state: LifecycleState
    full_name: str
    contact_email: str
    phone_number: str
    location: str
    years_experience: int
    desired_title: str | None
    key_skills: list[str] | None
    preferred_languages: list[str] | None
    profile_url: str | None
    summary: str | None
    # Candidate-visible decline message; present only once Declined (6.7).
    decline_message: str | None
    created_at: datetime
    updated_at: datetime


class CandidateRecordSelf(_CandidateRecordBase):
    """The candidate's own view. No internal review rationale field exists on it (2.7)."""


class CandidateRecordAdmin(_CandidateRecordBase):
    """Everything an HL_Admin may see for the record."""

    account_identifier: str
    is_current: bool
    declined_at: datetime | None


class CandidatePageAdmin(BaseModel):
    """One page of the HL_Admin candidate list (ui-integration-and-demo-readiness 6.1).

    ``total`` counts every record matching the filter and search, ignoring the
    cursor; ``next_cursor`` is null on the last page.
    """

    items: list[CandidateRecordAdmin]
    next_cursor: str | None
    total: int
