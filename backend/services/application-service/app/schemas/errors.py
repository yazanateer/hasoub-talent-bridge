from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str
    message: str
    # The first offending field; ``fields`` lists every offending field.
    field: str | None = None
    fields: list[str] = Field(default_factory=list)
    # Present on a transition conflict, and on an existing-referral-request conflict:
    # the current status of the row concerned.
    current_status: str | None = None
    # Present only on an existing-referral-request conflict: that request's id
    # (referral-requests 2.2, 2.3).
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
