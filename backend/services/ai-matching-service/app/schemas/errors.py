"""The shared error envelope (the spec-2 shape used across services)."""

from typing import Any

from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    field: str | None = None
    # Machine-readable context, e.g. {score, band} on below_threshold_confirmation_required.
    detail: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
