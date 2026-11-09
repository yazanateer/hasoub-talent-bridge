"""The sequence shared by both admin note tables.

Draws one global creation order across the two tiers, the stable tie-break when
notes are listed together (candidate-file-and-admin-notes 5.6). It holds no data,
so the AI-usable model may depend on it without any path to human-only notes.
"""

from sqlalchemy import Sequence

from app.db.base import Base

ADMIN_NOTE_SEQ = Sequence("admin_note_seq", metadata=Base.metadata)
