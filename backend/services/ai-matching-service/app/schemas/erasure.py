"""The erasure contract published to candidate-service (candidate-file-and-admin-notes D1)."""

from pydantic import BaseModel, Field

OpaqueId = str


class ErasureRequestIn(BaseModel):
    erasure_id: str = Field(min_length=1, max_length=64)
    record_id: str = Field(min_length=1, max_length=64)
    cv_version_ids: list[OpaqueId] = Field(max_length=1000)


class ErasureAckOut(BaseModel):
    erasure_id: str
    erased_cv_version_ids: list[str]
