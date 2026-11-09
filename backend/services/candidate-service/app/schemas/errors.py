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
    # Set on cv_file_too_large: the applicable Maximum_File_Size (CV 2.4).
    max_file_size_bytes: int | None = None
    # Set on CV status conflicts: the version's current Parse_Status (CV 7.5).
    parse_status: str | None = None
    # Set on scheduling and lifecycle conflicts: the current request status, Meeting
    # status or Lifecycle_State (one-on-one-scheduling 1.6, 1.10, 4.5, 11.5).
    current_status: str | None = None
    # Set on deletion request conflicts: the request's current Deletion_Status (12.5, 13.2).
    deletion_status: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
