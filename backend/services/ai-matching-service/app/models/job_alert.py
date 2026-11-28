"""Job-alert tables (job-alerts design "Data Models").

``job_alert_setting`` is a Candidate's choice to receive Job_Alerts (4.1).
``job_alert_item`` is one (account, job) pair found at an Alert_Run, and what
became of it: only ``pending`` items ever change state, so a job is never sent
twice (1.2) and never sent after being off (4.4). ``job_alert`` is one email; the
unique (account, business date) pair is what keeps it to one a day, even when a
run is started twice (2.1, 5.3). ``job_alert_run`` records each day's run, and a
row dated ``BASELINE_DATE`` marks the one-time baseline (1.8).

Every identifier is ai-matching-service's opaque copy of another service's id; no
email, name or other contact field is stored here.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

ITEM_STATES = ("pending", "sent", "suppressed", "applied")
ALERT_STATES = ("preparing", "sent", "failed")
# job_alert_run's business_date for the one-time baseline (1.8).
BASELINE_DATE = date(1, 1, 1)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class JobAlertSetting(Base):
    """One Candidate's Alert_Setting, keyed by account (4.1, 4.6)."""

    __tablename__ = "job_alert_setting"

    account_identifier: Mapped[str] = mapped_column(String(64), primary_key=True)
    record_id: Mapped[str] = mapped_column(String(64), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class JobAlert(Base):
    """One Job_Alert email to one Candidate on one business day (2.1, 5.1, 5.3)."""

    __tablename__ = "job_alert"
    __table_args__ = (
        UniqueConstraint("account_identifier", "business_date", name="uq_job_alert_account_day"),
        CheckConstraint(_in("state", ALERT_STATES), name="ck_job_alert_state"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_identifier: Mapped[str] = mapped_column(String(64))
    business_date: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(Text)
    # The Jobs listed in the email (5.1).
    job_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobAlertItem(Base):
    """One (account, job) pair found at an Alert_Run, and what became of it (1.2, 4.4)."""

    __tablename__ = "job_alert_item"
    __table_args__ = (
        CheckConstraint(_in("state", ITEM_STATES), name="ck_job_alert_item_state"),
        Index("ix_job_alert_item_state_account", "state", "account_identifier"),
    )

    account_identifier: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[str] = mapped_column(Text)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    job_alert_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job_alert.id", ondelete="SET NULL")
    )


class JobAlertRun(Base):
    """One day's Alert_Run; ``BASELINE_DATE`` marks the one-time baseline (1.8, 2.6)."""

    __tablename__ = "job_alert_run"

    business_date: Mapped[date] = mapped_column(Date, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    skipped: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    failed: Mapped[int] = mapped_column(Integer, server_default=text("0"))
