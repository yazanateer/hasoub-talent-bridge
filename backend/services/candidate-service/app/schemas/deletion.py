"""Deletion request shapes (candidate-file-and-admin-notes, Requirements 12 to 14).

``DeletionRequestSelf`` and ``DeletionRequestAdmin`` are separate models; the
Candidate's shape carries no admin identifier and no erasure working state.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import DeletionStatus


class DeletionRequestSelf(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: DeletionStatus
    requested_at: datetime
    updated_at: datetime


class DeletionRequestAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    record_id: uuid.UUID
    status: DeletionStatus
    requested_at: datetime
    updated_at: datetime
    fulfilled_by: str | None
    completed_at: datetime | None
    # A failure code from the last erasure attempt; never personal data.
    last_error_code: str | None


class ErasureTombstoneOut(BaseModel):
    """Exactly what is retained after erasure (14.1)."""

    model_config = ConfigDict(from_attributes=True)

    record_id: uuid.UUID
    erased_at: datetime
    fulfilled_by: str
    deletion_request_id: uuid.UUID
