"""Referrer_Thread request and response shapes (threads Requirements 6 to 9, 10, 11, 13, 20).

``*Admin`` and ``*Referrer`` shapes are separate, unrelated models (9.5): only the
Admin shapes carry an author or actor Account_Identifier (9.6, 10.4). No shape has
a Candidate field (9.7), and Thread_Events have no body or subject field (13.3).
Request models ignore author, Role, Author_Label, timestamp and position fields
(10.2, 9.12) but reject participant, recipient and visibility fields (9.9).
Validation messages are fixed strings that never echo input (17.5).
"""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.referrer_thread import AnchorType, ThreadEventType

SUBJECT_MAX = 200
BODY_MAX = 5000
POST_KEY_MAX = 64
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100

# Characters with the Unicode White_Space property, the only ones trimmed (11.1).
UNICODE_WHITE_SPACE = "\u0009\u000a\u000b\u000c\u000d \u0085                 　"

# Fields that would choose who takes part or sees a Message (9.9).
PARTICIPANT_FIELDS = frozenset(
    {"participants", "participant", "recipients", "recipient", "visibility", "visible_to"}
)
# Targets a Referrer may never address in a request body (9.8).
REFERRER_FORBIDDEN_TARGETS = frozenset(
    {
        "candidate_record_id",
        "candidate_thread_id",
        "candidate_id",
        "referrer_account_id",
        "account_id",
    }
)


def trim(value: str) -> str:
    """Remove leading and trailing White_Space only; every other character is kept."""
    return value.strip(UNICODE_WHITE_SPACE)


def _text(value: object, *, name: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"The {name} must be text.")
    trimmed = trim(value)
    if "\x00" in trimmed:
        raise ValueError(f"The {name} must not contain a NUL character.")
    if not trimmed:
        raise ValueError(f"The {name} must not be empty.")
    if len(trimmed) > maximum:
        raise ValueError(f"The {name} must be at most {maximum} characters.")
    return trimmed


def participant_fields(payload: dict[str, Any]) -> list[str]:
    return sorted(PARTICIPANT_FIELDS & payload.keys())


def referrer_forbidden_targets(payload: dict[str, Any]) -> list[str]:
    return sorted(REFERRER_FORBIDDEN_TARGETS & payload.keys())


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    body: str = Field(description="Plain text, 1 to 5000 characters after trimming.")
    post_key: str = Field(description="Client idempotency key, 1 to 64 characters after trimming.")

    @field_validator("body", mode="before")
    @classmethod
    def _body(cls, value: object) -> str:
        return _text(value, name="message body", maximum=BODY_MAX)

    @field_validator("post_key", mode="before")
    @classmethod
    def _post_key(cls, value: object) -> str:
        return _text(value, name="post key", maximum=POST_KEY_MAX)


class ThreadStartIn(MessageIn):
    subject: str = Field(description="Plain text, 1 to 200 characters after trimming.")

    @field_validator("subject", mode="before")
    @classmethod
    def _subject(cls, value: object) -> str:
        return _text(value, name="subject", maximum=SUBJECT_MAX)


# Responses.


class _MessageBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    author_label: str
    body: str
    created_at: datetime


class MessageReferrer(_MessageBase):
    """A Message in the Thread_Referrer_View: an `HL` author is the label only (9.6)."""


class MessageAdmin(_MessageBase):
    author_account_id: uuid.UUID


class _SummaryBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject: str
    created_at: datetime
    last_message_at: datetime
    message_count: int
    anchor_type: AnchorType
    referral_job_id: uuid.UUID | None


class ThreadSummaryReferrer(_SummaryBase):
    pass


class ThreadSummaryAdmin(_SummaryBase):
    referrer_account_id: uuid.UUID


class ThreadReferrerView(BaseModel):
    """One page of Messages. ``cursor`` names the last Message returned (or echoes the
    request's cursor when nothing is newer); ``next_cursor`` only when more follow."""

    thread: ThreadSummaryReferrer
    messages: list[MessageReferrer]
    cursor: str | None = None
    next_cursor: str | None = None


class ThreadAdminView(BaseModel):
    thread: ThreadSummaryAdmin
    messages: list[MessageAdmin]
    cursor: str | None = None
    next_cursor: str | None = None


class ThreadCreatedReferrer(BaseModel):
    thread: ThreadSummaryReferrer
    message: MessageReferrer


class ThreadCreatedAdmin(BaseModel):
    thread: ThreadSummaryAdmin
    message: MessageAdmin


class ThreadPageReferrer(BaseModel):
    items: list[ThreadSummaryReferrer]
    next_page_token: str | None = None


class ThreadPageAdmin(BaseModel):
    items: list[ThreadSummaryAdmin]
    next_page_token: str | None = None


class ThreadEventOut(BaseModel):
    """A Thread_Event as HL sees it: no Message body, no Thread_Subject (13.3)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    thread_id: uuid.UUID
    event_type: ThreadEventType
    actor_account_id: uuid.UUID
    author_label: str
    created_at: datetime


class ThreadEventPage(BaseModel):
    items: list[ThreadEventOut]
    next_page_token: str | None = None
