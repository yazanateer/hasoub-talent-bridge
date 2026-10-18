from datetime import datetime

from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    field: str | None = None
    # Every offending field of a validation error (Requirements 1.4, 2.4).
    fields: list[str] | None = None
    # Set on cooling_period_active: the earliest permitted re-registration (7.3).
    earliest_permitted_at: datetime | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
