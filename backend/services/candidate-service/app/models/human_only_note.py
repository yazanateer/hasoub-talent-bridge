import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.admin_note_seq import ADMIN_NOTE_SEQ


class HumanOnlyNote(Base):
    """An Admin_Note with Note_Tier ``Human_Only``; excluded from every AI_Path.

    Imported only by app/services/admin_notes.py and app/services/erasure.py. No
    module reachable by an internal caller or an outbound client may import it
    (candidate-file-and-admin-notes, Requirement 6).
    """

    __tablename__ = "admin_note_human_only"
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
