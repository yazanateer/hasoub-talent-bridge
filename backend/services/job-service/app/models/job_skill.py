import uuid

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import SkillKind, sql_in, string_enum


class JobSkill(Base):
    """One Skill_Entry on a job. ``name_key`` (casefolded, trimmed) is unique per job
    across both lists, so a duplicate is impossible at the database level (7.4)."""

    __tablename__ = "job_skill"
    __table_args__ = (
        UniqueConstraint("job_id", "name_key", name="uq_job_skill_job_name_key"),
        CheckConstraint(f"kind IN ({sql_in(SkillKind)})", name="ck_job_skill_kind"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id"), index=True)
    kind: Mapped[SkillKind] = mapped_column(string_enum(SkillKind, 12))
    position: Mapped[int] = mapped_column(SmallInteger)
    name: Mapped[str] = mapped_column(String(60))
    name_key: Mapped[str] = mapped_column(String(60))
