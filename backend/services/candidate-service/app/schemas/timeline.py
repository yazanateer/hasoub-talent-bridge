import uuid
from datetime import datetime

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
    """The candidate's view of a timeline entry; carries no internal rationale (8.6)."""


class TimelineEntryAdmin(_TimelineEntryBase):
    id: uuid.UUID
    seq: int
    record_id: uuid.UUID
    actor_id: str
