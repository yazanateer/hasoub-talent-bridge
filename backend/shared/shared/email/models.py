"""Table shape for Delivery_Records, as a declarative mixin with no Base.

Each owning service maps it onto its own Base, in its own database, with its own
``__tablename__`` and Alembic revision. The columns are technical only: no
domain field, no plaintext token, no message content and no Internal_Content.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .store import DeliveryStatus


class DeliveryRecordMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # SHA-256 hex digest of the caller's Idempotency_Key; dedup looks it up.
    idempotency_key: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[DeliveryStatus] = mapped_column(
        Enum(
            DeliveryStatus,
            name="email_delivery_status",
            values_callable=lambda e: [m.value for m in e],
        )
    )
    # Never exceeds the engine's Max_Attempts.
    attempts: Mapped[int] = mapped_column()
    template_id: Mapped[str] = mapped_column(String(64))
    # Digest of the recipient address, not the address itself.
    recipient_ref: Mapped[str] = mapped_column(String(80))
    correlation_ref: Mapped[str] = mapped_column(String(128))
    actor_id: Mapped[str | None] = mapped_column(String(64))
    outcome: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
