"""Shared extraction of stored job values for the per-audience schemas.

Only reads the ORM row; each audience schema decides which of these it exposes.
"""

from typing import Any

from app.models.enums import SkillKind
from app.models.job import Job
from app.schemas.common import SalaryRange


def salary_of(job: Job) -> SalaryRange | None:
    if job.salary_min is None or job.salary_max is None or job.salary_currency is None:
        return None
    return SalaryRange(minimum=job.salary_min, maximum=job.salary_max, currency=job.salary_currency)


def _skills(job: Job, kind: SkillKind) -> list[str]:
    return [s.name for s in sorted(job.skills, key=lambda s: s.position) if s.kind is kind]


def job_field_values(job: Job) -> dict[str, Any]:
    """The Job_Fields every staff audience sees (no status-derived values)."""
    return {
        "id": job.id,
        "title": job.title,
        "company_name": job.company_name,
        "location": job.location,
        "is_remote": job.is_remote,
        "employment_type": job.employment_type,
        "seniority": job.seniority,
        "description": job.description,
        "required_skills": _skills(job, SkillKind.REQUIRED),
        "nice_to_have_skills": _skills(job, SkillKind.NICE_TO_HAVE),
        "salary": salary_of(job),
        "application_link": job.application_link,
        "source": job.source,
        "posted_by": job.posted_by,
        "expiry_date": job.expiry_date,
        "status": job.status,
    }
