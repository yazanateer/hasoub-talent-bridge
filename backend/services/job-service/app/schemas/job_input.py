"""Job create, patch and status-change bodies.

Unknown keys are rejected (referrers-and-jobs 10.6); there is no ``source``,
``posted_by``, ``status`` or ``revision`` field, so a client can never set them
(7.10). Length, format and cross-field rules live in ``job_rules.validate_job_fields``
so that they apply to the merged result of a patch as well.
"""

from datetime import date
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.models.enums import EmploymentType, JobStatus, Seniority
from app.schemas.common import SalaryRange


class JobCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    company_name: str
    location: str = ""
    is_remote: bool = False
    employment_type: EmploymentType
    seniority: Seniority
    description: str
    required_skills: list[str] = []
    nice_to_have_skills: list[str] = []
    salary: SalaryRange | None = None
    application_link: str
    expiry_date: date


_NON_NULLABLE = (
    "title",
    "company_name",
    "location",
    "is_remote",
    "employment_type",
    "seniority",
    "description",
    "required_skills",
    "nice_to_have_skills",
    "application_link",
    "expiry_date",
)


class JobPatchIn(BaseModel):
    """Every field optional; presence is ``model_fields_set``. ``salary: null`` removes
    the range; ``null`` for any other field is a validation error."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    company_name: str | None = None
    location: str | None = None
    is_remote: bool | None = None
    employment_type: EmploymentType | None = None
    seniority: Seniority | None = None
    description: str | None = None
    required_skills: list[str] | None = None
    nice_to_have_skills: list[str] | None = None
    salary: SalaryRange | None = None
    application_link: str | None = None
    expiry_date: date | None = None

    @field_validator(*_NON_NULLABLE, mode="before")
    @classmethod
    def _reject_null(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("this field cannot be null")
        return value

    @model_validator(mode="after")
    def _at_least_one_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("an edit must change at least one field")
        return self


class JobStatusChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: JobStatus  # the target status
