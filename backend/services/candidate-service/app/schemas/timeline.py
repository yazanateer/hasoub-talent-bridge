import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.enums import LifecycleState, ParseStatus, TimelineEventType


class _TimelineEntryBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_type: TimelineEventType
    from_state: LifecycleState | None
    to_state: LifecycleState | None
    # Set on CV events instead of the lifecycle states (cv-upload-and-parsing 6.4).
    from_parse_status: ParseStatus | None = None
    to_parse_status: ParseStatus | None = None
    created_at: datetime


class TimelineEntrySelf(_TimelineEntryBase):
    """The candidate's view of a timeline entry; carries no internal rationale (8.6).

    Only allow-listed event types are ever rendered in this shape
    (app/services/timeline_visibility.py), and it has no ``detail``.
    """


class TimelineEntryAdmin(_TimelineEntryBase):
    id: uuid.UUID
    seq: int
    record_id: uuid.UUID
    actor_id: str
    # Event context, never a note body or other free text: scheduling entries carry
    # only scheduling_request_id, meeting_id and slot_start (one-on-one-scheduling
    # 12.7); CV entries carry version ids; note entries a note's id and tier;
    # deletion entries a request id and status (candidate-file-and-admin-notes 8.2).
    # Not on the Self view.
    detail: dict[str, Any] | None = None
