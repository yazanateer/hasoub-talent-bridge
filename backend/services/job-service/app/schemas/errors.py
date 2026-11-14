from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str
    message: str
    # The first offending field; ``fields`` lists every offending field (design D16).
    field: str | None = None
    fields: list[str] = Field(default_factory=list)
    # Present on a status conflict: the job's current status.
    current_status: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
