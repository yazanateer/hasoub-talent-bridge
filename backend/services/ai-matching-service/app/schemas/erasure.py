"""The erasure contract published to candidate-service (candidate-file-and-admin-notes D1)."""

from pydantic import BaseModel, Field

OpaqueId = str


class ErasureRequestIn(BaseModel):
    erasure_id: str = Field(min_length=1, max_length=64)
    record_id: str = Field(min_length=1, max_length=64)
    cv_version_ids: list[OpaqueId] = Field(max_length=1000)
    # job-alerts 1.2: optional and additive. When present, the job-alert rows keyed
    # by this account are erased with the artifacts (task 2.5); a request without
    # it keeps working unchanged.
    account_identifier: str | None = Field(default=None, min_length=1, max_length=64)


class ErasureAckOut(BaseModel):
    erasure_id: str
    erased_cv_version_ids: list[str]
