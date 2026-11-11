"""File_View_Audit_Log shapes (candidate-file-and-admin-notes, Requirement 10). HL_Admin only."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import ViewType


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    admin_identifier: str
    record_id: uuid.UUID
    view_type: ViewType
    # Set for cv_original_file views; null once the record is erased.
    cv_version_id: uuid.UUID | None
    viewed_at: datetime


class AuditLogPage(BaseModel):
    """Newest first; ``next_cursor`` fetches the following page, null on the last (10.2)."""

    entries: list[AuditEntryOut]
    next_cursor: str | None
