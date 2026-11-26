"""Skill-gap-insights tables: community counts, refresh runs, course links.

``community_skill_stat`` holds the exact counts behind Community_Insights; counts
below the Small_Group_Threshold are hidden only on the way out of the service
(skill-gap-insights 4.4), never stored rounded. ``insights_run`` records each
refresh, the newest row being current (4.7). ``course_link`` is the editable list
of HasoubLabs courses per skill (5.1); ``course_link_event`` is its append-only
history (5.5), kept without a foreign key so it outlives a removed link.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Integer, String, event
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# A skill token as Jobs store it: canonical, or the folded name a Job wrote.
SKILL_LENGTH = 200
COURSE_TITLE_LENGTH = 120
COURSE_URL_LENGTH = 2048
COURSE_LINK_ACTIONS = ("created", "updated", "removed")


class CourseLinkEventImmutable(Exception):
    """Raised on any attempt to modify or remove a course link history entry (5.5)."""


class CommunitySkillStat(Base):
    """One skill's counts across Open_Jobs and Eligible_Candidates (4.1)."""

    __tablename__ = "community_skill_stat"
    __table_args__ = (
        CheckConstraint(
            "jobs_required >= 0 AND jobs_nice_to_have >= 0 AND candidates_required_gap >= 0 "
            "AND candidates_any_gap >= 0 AND candidates_have >= 0",
            name="ck_community_skill_stat_counts",
        ),
    )

    skill: Mapped[str] = mapped_column(String(SKILL_LENGTH), primary_key=True)
    jobs_required: Mapped[int] = mapped_column(Integer)
    jobs_nice_to_have: Mapped[int] = mapped_column(Integer)
    candidates_required_gap: Mapped[int] = mapped_column(Integer)
    candidates_any_gap: Mapped[int] = mapped_column(Integer)
    candidates_have: Mapped[int] = mapped_column(Integer)


class InsightsRun(Base):
    """One Community_Insights refresh; the newest row describes the stored counts (4.7)."""

    __tablename__ = "insights_run"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    open_jobs: Mapped[int] = mapped_column(Integer)
    eligible_candidates: Mapped[int] = mapped_column(Integer)


class CourseLink(Base):
    """A HasoubLabs course or workshop attached to a skill by an HL_Admin (5.1)."""

    __tablename__ = "course_link"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    skill: Mapped[str] = mapped_column(String(SKILL_LENGTH), index=True)
    title: Mapped[str] = mapped_column(String(COURSE_TITLE_LENGTH))
    url: Mapped[str] = mapped_column(String(COURSE_URL_LENGTH))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_account_identifier: Mapped[str] = mapped_column(String(64))


class CourseLinkEvent(Base):
    """Append-only record of who created, changed or removed a course link, and when (5.5)."""

    __tablename__ = "course_link_event"
    __table_args__ = (
        CheckConstraint(
            "action IN ('created', 'updated', 'removed')", name="ck_course_link_event_action"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    link_id: Mapped[uuid.UUID] = mapped_column(index=True)
    action: Mapped[str] = mapped_column(String(16))
    skill: Mapped[str] = mapped_column(String(SKILL_LENGTH))
    title: Mapped[str] = mapped_column(String(COURSE_TITLE_LENGTH))
    url: Mapped[str] = mapped_column(String(COURSE_URL_LENGTH))
    actor_account_identifier: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@event.listens_for(CourseLinkEvent, "before_update")
@event.listens_for(CourseLinkEvent, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise CourseLinkEventImmutable("Course link history entries are append-only.")
