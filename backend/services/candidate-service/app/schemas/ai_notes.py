"""AI_Notes_Contract shapes (candidate-file-and-admin-notes, Requirement 7).

Exactly the note id, body and timestamps: no author, no tier, no contact field
(7.1, 7.6). A separate type from the admin file (7.3). This module is on the AI
side of the import wall and must never import the human-only note model or the
admin notes service.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel


class AiNote(BaseModel):
    note_id: uuid.UUID
    body: str
    created_at: datetime
    updated_at: datetime


class AiNotesForRecord(BaseModel):
    record_id: uuid.UUID
    notes: list[AiNote]
