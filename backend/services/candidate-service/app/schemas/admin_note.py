"""Admin note shapes (candidate-file-and-admin-notes, Requirement 5). HL_Admin only."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import NoteTier


class NoteCreateIn(BaseModel):
    """A new note. The tier is required and has no default (5.2, 5.3).

    The body is trimmed and length-checked in the service, so the error names
    ``body`` whatever the cause (5.4).
    """

    tier: NoteTier
    body: str


class NoteEditIn(BaseModel):
    """A replacement body. ``tier`` may be echoed back but never changes (5.7, 5.8)."""

    body: str
    tier: NoteTier | None = None


class AdminNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    record_id: uuid.UUID
    tier: NoteTier
    body: str
    author_identifier: str
    created_at: datetime
    updated_at: datetime
