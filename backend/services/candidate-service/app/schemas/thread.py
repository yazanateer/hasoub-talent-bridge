"""Candidate_Thread request and response shapes (threads Requirements 1 to 4, 10, 11, 20).

The HL_Admin and Candidate shapes are separate, unrelated models (4.6): only the
``*Admin`` shapes carry an author Account_Identifier (4.7, 4.8). Request models
never accept an author, Role, Author_Label, timestamp or position: unknown fields
are ignored, so a request that sends them stores exactly what one without them
would (10.2, 11.8). Validation messages are fixed strings and never echo input,
so no subject or body reaches an error body (17.5).
"""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Limits after trimming (Requirements 1.6, 1.7, 2.11).
SUBJECT_MAX = 200
BODY_MAX = 5000
POST_KEY_MAX = 64
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100

# Characters with the Unicode White_Space property, the only ones trimmed (11.1).
# str.strip() would also remove U+001C..U+001F, which are not White_Space.
UNICODE_WHITE_SPACE = "\u0009\u000a\u000b\u000c\u000d \u0085                 　"


def trim(value: str) -> str:
    """Remove leading and trailing White_Space only; every other character is kept."""
    return value.strip(UNICODE_WHITE_SPACE)


def _text(value: object, *, name: str, maximum: int, allow_nul: bool = False) -> str:
    if not isinstance(value, str):
        raise ValueError(f"The {name} must be text.")
    trimmed = trim(value)
    if not allow_nul and "\x00" in trimmed:
        raise ValueError(f"The {name} must not contain a NUL character.")
    if not trimmed:
        raise ValueError(f"The {name} must not be empty.")
    if len(trimmed) > maximum:
        raise ValueError(f"The {name} must be at most {maximum} characters.")
    return trimmed


class _PostKeyIn(BaseModel):
    # Unknown fields (author, role, label, timestamp, position) are ignored (10.2).
    model_config = ConfigDict(extra="ignore")

    post_key: str = Field(
        description="Client idempotency key, 1 to 64 characters after trimming (2.8, 2.11)."
    )

    @field_validator("post_key", mode="before")
    @classmethod
    def _post_key(cls, value: object) -> str:
        return _text(value, name="post key", maximum=POST_KEY_MAX)


class MessageIn(_PostKeyIn):
    body: str = Field(description="Plain text, 1 to 5000 characters after trimming.")

    @field_validator("body", mode="before")
    @classmethod
    def _body(cls, value: object) -> str:
        return _text(value, name="message body", maximum=BODY_MAX)


class ThreadStartIn(MessageIn):
    subject: str = Field(description="Plain text, 1 to 200 characters after trimming.")

    @field_validator("subject", mode="before")
    @classmethod
    def _subject(cls, value: object) -> str:
        return _text(value, name="subject", maximum=SUBJECT_MAX)


# Request fields a Candidate may never send: the anchor is derived from the
# Session alone (1.3).
CANDIDATE_FORBIDDEN_FIELDS = frozenset({"candidate_record_id", "record_id"})


def supplied_forbidden_fields(payload: dict[str, Any]) -> list[str]:
    return sorted(CANDIDATE_FORBIDDEN_FIELDS & payload.keys())


# Responses.


class _MessageBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    author_label: str
    body: str
    created_at: datetime


class MessageCandidate(_MessageBase):
    """A Message in the Thread_Candidate_View: the author is the label only (4.8, 10.4)."""


class MessageAdmin(_MessageBase):
    """A Message in the Thread_Admin_View, with the author's Account_Identifier (4.7)."""

    author_account_id: str


class _ThreadSummaryBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject: str
    created_at: datetime
    last_message_at: datetime
    message_count: int


class ThreadSummaryCandidate(_ThreadSummaryBase):
    pass


class ThreadSummaryAdmin(_ThreadSummaryBase):
    candidate_record_id: uuid.UUID


class ThreadCandidateView(BaseModel):
    """One page of a Thread's Messages for its Candidate.

    ``cursor`` identifies the last Message returned, or echoes the request's cursor
    when nothing is newer (3.4); ``next_cursor`` is present only when more Messages
    follow (3.3, 20.7).
    """

    thread: ThreadSummaryCandidate
    messages: list[MessageCandidate]
    cursor: str | None = None
    next_cursor: str | None = None


class ThreadAdminView(BaseModel):
    thread: ThreadSummaryAdmin
    messages: list[MessageAdmin]
    cursor: str | None = None
    next_cursor: str | None = None


class ThreadCreatedCandidate(BaseModel):
    thread: ThreadSummaryCandidate
    message: MessageCandidate


class ThreadCreatedAdmin(BaseModel):
    thread: ThreadSummaryAdmin
    message: MessageAdmin


class ThreadPageCandidate(BaseModel):
    items: list[ThreadSummaryCandidate]
    # Absent on the last page (20.7).
    next_page_token: str | None = None


class ThreadPageAdmin(BaseModel):
    items: list[ThreadSummaryAdmin]
    next_page_token: str | None = None
