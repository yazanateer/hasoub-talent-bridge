from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str
    message: str
    # The first offending field; ``fields`` lists every offending field.
    field: str | None = None
    fields: list[str] = Field(default_factory=list)
    # Present on a state conflict: the state the resource is currently in.
    current_state: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
