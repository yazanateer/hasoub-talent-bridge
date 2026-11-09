"""Shapes of the internal matching contract (matching-and-scoring C1, C2, C6).

Consumed only by ai-matching-service behind the internal service key. No shape
carries a contact field, a storage reference or an internal address (NFR 1.3);
``EligibleProfileOut`` is built from the service's dataclasses, which already
omit them, so a new column can never leak by accident.
"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import LifecycleState


class EligibleProfileFieldsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    full_name: str
    location: str
    years_experience: int
    desired_title: str | None
    key_skills: list[str]
    preferred_languages: list[str]
    summary: str | None


class EligibleProfileOut(BaseModel):
    """One C1 item. ``facts_version_id`` and ``facts`` are null until Confirmed (5.9)."""

    model_config = ConfigDict(from_attributes=True)

    record_id: uuid.UUID
    account_identifier: str
    lifecycle_state: LifecycleState
    facts_version_id: uuid.UUID | None
    profile: EligibleProfileFieldsOut
    facts: dict[str, Any] | None
    updated_at: datetime


class EligibleProfilePageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[EligibleProfileOut]
    next_cursor: str | None


class AiUsableNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    note_id: uuid.UUID
    text: str
    updated_at: datetime


class NotesOut(BaseModel):
    """C2: only AI-usable notes exist in this shape; there is no tier field to ask for."""

    model_config = ConfigDict(from_attributes=True)

    record_id: uuid.UUID
    notes: list[AiUsableNoteOut]
    fingerprint: str


class TimelineEventIn(BaseModel):
    """C6: the override event. Only ``match_override_recommended`` is accepted."""

    record_id: uuid.UUID
    event_type: Literal["match_override_recommended"]
    actor_id: Annotated[str, Field(min_length=1, max_length=64)]
    detail: Annotated[dict[str, Any], Field(max_length=20)]
    idempotency_key: Annotated[str, Field(min_length=1, max_length=128)]
