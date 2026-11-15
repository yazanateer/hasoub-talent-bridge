"""Pure job rules: normalization, field validation, Is_Open and the row-level scope.

No FastAPI and no database I/O. ``JobScope.to_sql`` builds a SQL predicate that
must select exactly the rows ``JobScope.matches`` accepts.
"""

import re
import uuid
from dataclasses import dataclass, replace
from datetime import date
from typing import Protocol
from urllib.parse import urlsplit

from sqlalchemy import ColumnElement, and_, true

from app.models.enums import (
    MAX_SKILL_LENGTH,
    MAX_SKILLS,
    EmploymentType,
    JobSource,
    JobStatus,
    Seniority,
)
from app.models.job import Job
from app.schemas.common import SalaryRange
from app.schemas.job_input import JobCreateIn, JobPatchIn

TITLE_MAX = 200
COMPANY_NAME_MAX = 200
LOCATION_MAX = 200
DESCRIPTION_MAX = 10_000
APPLICATION_LINK_MAX = 2048
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_ALLOWED_SCHEMES = frozenset({"http", "https"})

# Every editable Job_Field, in display order. ``source`` and ``posted_by`` are not here.
EDITABLE_FIELDS = (
    "title",
    "company_name",
    "location",
    "is_remote",
    "employment_type",
    "seniority",
    "description",
    "required_skills",
    "nice_to_have_skills",
    "salary",
    "application_link",
    "expiry_date",
)


@dataclass(frozen=True)
class FieldError:
    field: str
    message: str


@dataclass(frozen=True)
class JobFields:
    """The editable Job_Fields after trimming. Interior text is kept exactly (7.9)."""

    title: str
    company_name: str
    location: str
    is_remote: bool
    employment_type: EmploymentType
    seniority: Seniority
    description: str
    required_skills: tuple[str, ...]
    nice_to_have_skills: tuple[str, ...]
    salary: SalaryRange | None
    application_link: str
    expiry_date: date


def skill_key(name: str) -> str:
    """The case-insensitive identity of a Skill_Entry: trimmed, then casefolded."""
    return name.strip().casefold()


def _trim_skills(skills: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    return tuple(skill.strip() for skill in skills)


def normalize_job_input(raw: JobCreateIn) -> JobFields:
    return JobFields(
        title=raw.title.strip(),
        company_name=raw.company_name.strip(),
        location=raw.location.strip(),
        is_remote=raw.is_remote,
        employment_type=raw.employment_type,
        seniority=raw.seniority,
        description=raw.description.strip(),
        required_skills=_trim_skills(raw.required_skills),
        nice_to_have_skills=_trim_skills(raw.nice_to_have_skills),
        salary=raw.salary,
        application_link=raw.application_link.strip(),
        expiry_date=raw.expiry_date,
    )


def merge_patch(current: JobFields, patch: JobPatchIn) -> JobFields:
    """Apply the fields present in ``patch`` (normalized) over ``current``."""
    changes: dict[str, object] = {}
    for name in patch.model_fields_set:
        value = getattr(patch, name)
        if isinstance(value, str):
            value = value.strip()
        elif isinstance(value, list):
            value = _trim_skills(value)
        changes[name] = value
    return replace(current, **changes)  # type: ignore[arg-type]


def changed_fields(before: JobFields, after: JobFields) -> list[str]:
    return [name for name in EDITABLE_FIELDS if getattr(before, name) != getattr(after, name)]


def _check_url(value: str) -> str | None:
    if not value:
        return "The application link is required."
    if len(value) > APPLICATION_LINK_MAX:
        return f"The application link must be at most {APPLICATION_LINK_MAX} characters."
    if any(ch.isspace() for ch in value):
        return "The application link must not contain whitespace."
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError:
        return "The application link is not a valid URL."
    if parts.scheme.lower() not in _ALLOWED_SCHEMES:
        return "The application link must use http or https."
    if not parts.hostname:
        return "The application link must include a host."
    return None


def _check_text(name: str, value: str, maximum: int, *, required: bool) -> FieldError | None:
    if required and not value:
        return FieldError(name, "This field is required.")
    if len(value) > maximum:
        return FieldError(name, f"This field must be at most {maximum} characters.")
    return None


def _check_skill_list(name: str, skills: tuple[str, ...]) -> FieldError | None:
    if len(skills) > MAX_SKILLS:
        return FieldError(name, f"At most {MAX_SKILLS} skills are allowed.")
    for skill in skills:
        if not skill:
            return FieldError(name, "A skill cannot be empty.")
        if len(skill) > MAX_SKILL_LENGTH or len(skill_key(skill)) > MAX_SKILL_LENGTH:
            return FieldError(name, f"A skill must be at most {MAX_SKILL_LENGTH} characters.")
    keys = [skill_key(skill) for skill in skills]
    if len(set(keys)) != len(keys):
        return FieldError(name, "A skill is listed more than once.")
    return None


def validate_job_fields(
    fields: JobFields, *, today: date, previous_expiry: date | None
) -> list[FieldError]:
    """Every violated rule, one entry per offending field (7.2-7.8, 9.5, 9.6).

    On create (``previous_expiry`` is None) the expiry date must be on or after
    ``today``. On edit, the rule applies only when the submitted date differs from
    the stored one (design D8).
    """
    errors: list[FieldError] = []

    def add(error: FieldError | None) -> None:
        if error is not None and all(e.field != error.field for e in errors):
            errors.append(error)

    add(_check_text("title", fields.title, TITLE_MAX, required=True))
    add(_check_text("company_name", fields.company_name, COMPANY_NAME_MAX, required=True))
    add(_check_text("location", fields.location, LOCATION_MAX, required=False))
    if not fields.location and not fields.is_remote:
        add(FieldError("location", "Give a location or mark the job as remote."))
    add(_check_text("description", fields.description, DESCRIPTION_MAX, required=True))
    add(_check_skill_list("required_skills", fields.required_skills))
    add(_check_skill_list("nice_to_have_skills", fields.nice_to_have_skills))
    required_keys = {skill_key(s) for s in fields.required_skills}
    if any(skill_key(s) in required_keys for s in fields.nice_to_have_skills):
        add(FieldError("nice_to_have_skills", "A skill appears in both skill lists."))
    url_error = _check_url(fields.application_link)
    if url_error:
        add(FieldError("application_link", url_error))
    salary = fields.salary
    if salary is not None and (
        salary.minimum < 0
        or salary.maximum < 0
        or salary.minimum > salary.maximum
        or not _CURRENCY_RE.fullmatch(salary.currency)
    ):
        add(
            FieldError(
                "salary",
                "The salary needs non-negative amounts, a minimum not above the maximum, "
                "and a three-letter currency code.",
            )
        )
    expiry_checked = previous_expiry is None or fields.expiry_date != previous_expiry
    if expiry_checked and fields.expiry_date < today:
        add(FieldError("expiry_date", "The expiry date cannot be in the past."))
    return errors


def is_open(status: JobStatus, expiry_date: date, today: date) -> bool:
    """Is_Open, derived at read time: Open and not past its expiry date (UTC)."""
    return status is JobStatus.OPEN and today <= expiry_date


class JobRecordLike(Protocol):
    @property
    def posted_by(self) -> uuid.UUID: ...

    @property
    def source(self) -> JobSource: ...

    @property
    def status(self) -> JobStatus: ...

    @property
    def expiry_date(self) -> date: ...


@dataclass(frozen=True, kw_only=True)
class JobScope:
    """The row-level rule applied to every list and read (16.4, 16.5).

    A Referrer scope is ``posted_by=<self>, source=Referral``; a Candidate scope is
    ``open_only=True``; an admin or contract scope is unrestricted.
    """

    posted_by: uuid.UUID | None = None
    source: JobSource | None = None
    open_only: bool = False
    today: date

    def matches(self, job: JobRecordLike) -> bool:
        if self.posted_by is not None and job.posted_by != self.posted_by:
            return False
        if self.source is not None and job.source != self.source:
            return False
        return not self.open_only or is_open(job.status, job.expiry_date, self.today)

    def to_sql(self) -> ColumnElement[bool]:
        clauses: list[ColumnElement[bool]] = []
        if self.posted_by is not None:
            clauses.append(Job.posted_by == self.posted_by)
        if self.source is not None:
            clauses.append(Job.source == self.source)
        if self.open_only:
            clauses.append(open_predicate(self.today))
        return and_(true(), *clauses)


def open_predicate(today: date) -> ColumnElement[bool]:
    """The SQL form of ``is_open``."""
    return and_(Job.status == JobStatus.OPEN, Job.expiry_date >= today)
