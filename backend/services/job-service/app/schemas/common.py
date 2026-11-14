from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator


class SalaryRange(BaseModel):
    """Annual salary range. Bounds (non-negative, min <= max, ``^[A-Z]{3}$``) are
    checked by ``validate_job_fields`` so every offending field is reported together."""

    model_config = ConfigDict(extra="forbid")

    minimum: int
    maximum: int
    currency: str


class Page[T](BaseModel):
    """Keyset page: no total, so nothing about rows outside the scope can leak (11.5)."""

    items: list[T]
    next_cursor: str | None


class ReferralCountRead(BaseModel):
    """The Referral_Count slot: ``count`` is null exactly when ``available`` is false."""

    available: bool
    count: int | None

    @model_validator(mode="after")
    def _count_iff_available(self) -> Self:
        if self.available != (self.count is not None):
            raise ValueError("count must be set exactly when available is true")
        return self
