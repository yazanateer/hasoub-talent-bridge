import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import Provider, sql_in, string_enum


class ExternalSource(Base):
    """One place to read one External_Company's open jobs from one Provider.

    Stored not Enabled (1.2); any configuration edit or removal switches it off
    again (1.3). A removed Source keeps its row and history (1.9).
    """

    __tablename__ = "external_source"
    __table_args__ = (
        CheckConstraint(f"provider IN ({sql_in(Provider)})", name="ck_external_source_provider"),
        CheckConstraint("source_identifier <> ''", name="ck_external_source_identifier"),
        CheckConstraint("min_interval_hours >= 0", name="ck_external_source_min_interval"),
        CheckConstraint(
            "removed_at IS NULL OR NOT enabled", name="ck_external_source_removed_not_enabled"
        ),
        UniqueConstraint(
            "provider", "source_identifier", name="uq_external_source_provider_identifier"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    external_company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("external_company.id"), index=True
    )
    provider: Mapped[Provider] = mapped_column(string_enum(Provider, 16))
    # Board token, page URL, ... depending on the Provider (external_source_rules).
    source_identifier: Mapped[str] = mapped_column(String(500))
    enabled: Mapped[bool] = mapped_column(server_default=text("false"), default=False)
    min_interval_hours: Mapped[float] = mapped_column(Float)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
