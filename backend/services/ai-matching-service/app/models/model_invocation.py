import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ModelInvocation(Base):
    """One call to the model or embedding client, for observability (8.4).

    ``input_ids`` carries identifiers only (record id, job id, a query hash); no
    name, CV text, note text or query text is ever stored here.
    """

    __tablename__ = "model_invocation"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # explain / guide / parse_query / embed
    purpose: Mapped[str] = mapped_column(String(32), index=True)
    input_ids: Mapped[dict[str, Any]] = mapped_column(JSONB)
    duration_ms: Mapped[int] = mapped_column(Integer)
    # ok / grounded_dropped:<n> / error
    outcome: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
