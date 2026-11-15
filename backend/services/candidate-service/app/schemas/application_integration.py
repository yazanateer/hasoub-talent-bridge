"""Shapes of the internal contracts served to application-service
(applications-external-flow): candidate lookup v1 and placement v1.

Consumed only behind the internal service key. The lookup carries the record id,
the full name and the lifecycle state, and nothing else: no contact field, no
note, no one-on-one write-up, no assessment (12.8). The placement response
carries only the resulting lifecycle state and whether it was already applied
(10.10). An additive field is a compatible change; a removal, rename or type
change requires a ``/internal/v2/applications`` path.
"""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import LifecycleState

# Upper bound on identifiers in one lookup request.
MAX_LOOKUP_IDS = 100

CONTRACT_SEMANTICS = """\
Candidate contracts for application-service, v1.

- Only current, non-erased candidate records are matched.
- The lookup returns the record id, full name and lifecycle state only.
- A placement moves a candidate from `Approved_Active` to `Placed`. It is
  idempotent: a candidate who is already `Placed` gets `already_placed = true`.
  Any other state is a 409 carrying `current_state`, and nothing changes.

Versioning: additive fields are compatible; removing, renaming or retyping a
field requires `/internal/v2/applications`.
"""


class CandidateLookupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_identifiers: Annotated[list[uuid.UUID], Field(min_length=1, max_length=MAX_LOOKUP_IDS)]


class CandidateLookupItem(BaseModel):
    account_identifier: uuid.UUID
    record_id: uuid.UUID
    full_name: str
    lifecycle_state: LifecycleState


class CandidateLookupOut(BaseModel):
    items: list[CandidateLookupItem]
    not_found: list[uuid.UUID]


class PlacementIn(BaseModel):
    """The Placement_Request. ``actor_id`` is an account id, or ``system``."""

    model_config = ConfigDict(extra="forbid")

    account_identifier: uuid.UUID
    application_id: uuid.UUID
    actor_id: Annotated[str, Field(min_length=1, max_length=64)]
    actor_kind: Literal["Candidate", "HL_Admin", "System"]
    idempotency_key: Annotated[str, Field(min_length=1, max_length=128)]


class PlacementOut(BaseModel):
    lifecycle_state: LifecycleState
    already_placed: bool


class PlacementConflictOut(BaseModel):
    """409 body: the candidate is neither Approved_Active nor Placed."""

    current_state: LifecycleState
