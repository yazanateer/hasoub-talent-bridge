import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import (
    EmploymentType,
    JobReason,
    JobSource,
    JobStatus,
    Seniority,
    sql_in,
    string_enum,
)
from app.models.job_skill import JobSkill


class Job(Base):
    """A job owned by job-service. ``posted_by`` is an opaque account id: no foreign
    key, and no Referrer name or approval state beside it (referrers-and-jobs 17.4)."""

    __tablename__ = "job"
    __table_args__ = (
        CheckConstraint("location <> '' OR is_remote", name="ck_job_location_or_remote"),
        CheckConstraint(
            f"employment_type IN ({sql_in(EmploymentType)})", name="ck_job_employment_type"
        ),
        CheckConstraint(f"seniority IN ({sql_in(Seniority)})", name="ck_job_seniority"),
        CheckConstraint(f"source IN ({sql_in(JobSource)})", name="ck_job_source"),
        CheckConstraint(f"status IN ({sql_in(JobStatus)})", name="ck_job_status"),
        CheckConstraint("revision >= 1", name="ck_job_revision"),
        CheckConstraint(
            "salary_currency IS NULL OR salary_currency ~ '^[A-Z]{3}$'",
            name="ck_job_salary_currency",
        ),
        CheckConstraint(
            "(salary_min IS NULL AND salary_max IS NULL AND salary_currency IS NULL) OR "
            "(salary_min IS NOT NULL AND salary_max IS NOT NULL AND salary_currency IS NOT NULL "
            "AND 0 <= salary_min AND salary_min <= salary_max)",
            name="ck_job_salary_range",
        ),
        CheckConstraint(
            "closed_reason IS NULL OR closed_reason IN ('Closed', 'Expired')",
            name="ck_job_closed_reason",
        ),
        CheckConstraint(
            "(status = 'Closed') = (closed_reason IS NOT NULL) "
            "AND (closed_reason IS NULL) = (closed_at IS NULL)",
            name="ck_job_closed_fields",
        ),
        Index("ix_job_created_id", text("created_at DESC"), text("id DESC")),
        Index("ix_job_posted_by_created", "posted_by", text("created_at DESC"), text("id DESC")),
        Index(
            "ix_job_open_expiry",
            "status",
            "expiry_date",
            postgresql_where=text("status IN ('Open', 'Paused')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(200))
    company_name: Mapped[str] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(200), server_default="", default="")
    is_remote: Mapped[bool] = mapped_column(server_default=text("false"), default=False)
    employment_type: Mapped[EmploymentType] = mapped_column(string_enum(EmploymentType, 16))
    seniority: Mapped[Seniority] = mapped_column(string_enum(Seniority, 8))
    description: Mapped[str] = mapped_column(Text)
    # Annual amounts (A11); all three set or all three null.
    salary_min: Mapped[int | None] = mapped_column(BigInteger)
    salary_max: Mapped[int | None] = mapped_column(BigInteger)
    salary_currency: Mapped[str | None] = mapped_column(String(3))
    # For a Referral job this is the Referrer's personal referral link (A1).
    application_link: Mapped[str] = mapped_column(String(2048))
    # Set at creation from the session and never updated (7.10).
    source: Mapped[JobSource] = mapped_column(string_enum(JobSource, 10))
    posted_by: Mapped[uuid.UUID] = mapped_column()
    expiry_date: Mapped[date] = mapped_column(Date)
    status: Mapped[JobStatus] = mapped_column(string_enum(JobStatus, 6))
    revision: Mapped[int] = mapped_column(server_default=text("1"), default=1)
    closed_reason: Mapped[JobReason | None] = mapped_column(string_enum(JobReason, 10))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    skills: Mapped[list[JobSkill]] = relationship(
        order_by=(JobSkill.kind, JobSkill.position),
        lazy="selectin",
        cascade="all, delete-orphan",
    )
