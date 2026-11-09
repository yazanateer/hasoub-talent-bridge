import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.admin_note_seq import ADMIN_NOTE_SEQ


class AiUsableNote(Base):
    """An Admin_Note with Note_Tier ``AI_Usable``.

    Private from the Candidate; the only note table the AI_Notes_Contract reads.
    Deliberately unrelated to ``HumanOnlyNote``: the tier of a note is the table it
    is in, so it cannot change after creation (5.7) and no query against this table
    can return a human-only note (6.3).
    """

    __tablename__ = "admin_note_ai_usable"
    # Fetch the sequence value with RETURNING so it is loaded after insert.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    note_seq: Mapped[int] = mapped_column(
        BigInteger, ADMIN_NOTE_SEQ, server_default=ADMIN_NOTE_SEQ.next_value()
    )
    record_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate_record.id"), index=True)
    author_identifier: Mapped[str] = mapped_column(String(64))
    # Trimmed, 1 to 5000 characters; enforced in app/services/admin_notes.py.
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
