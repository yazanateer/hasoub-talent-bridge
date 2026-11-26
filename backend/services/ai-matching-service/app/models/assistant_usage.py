from datetime import date

from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AssistantUsage(Base):
    """How many Questions one account asked the Assistant on one local day.

    Counts only (ai-help-assistant 5.2, 6.4): no Question or Answer text is stored.
    Rows older than a week are deleted by the reconciler.
    """

    __tablename__ = "assistant_usage"

    account_identifier: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The day in Asia/Jerusalem, the Platform's local time.
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
