import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator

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


THREAD_EVENT_TYPES = frozenset(
    {TimelineEventType.THREAD_STARTED, TimelineEventType.THREAD_MESSAGE_POSTED}
)


class TimelineEntrySelf(_TimelineEntryBase):
    """The candidate's view of a timeline entry; carries no internal rationale (8.6).

    Only allow-listed event types are ever rendered in this shape
    (app/services/timeline_visibility.py), and it has no ``detail`` or actor. A
    thread entry adds only its Thread id and Author_Label (threads 12.5).
    """

    thread_id: uuid.UUID | None = None
    author_label: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _thread_fields(cls, data: Any) -> Any:
        event_type = getattr(data, "event_type", None)
        if event_type not in THREAD_EVENT_TYPES:
            return data
        detail = getattr(data, "detail", None) or {}
        return {
            "event_type": event_type,
            "from_state": None,
            "to_state": None,
            "created_at": data.created_at,
            "thread_id": detail.get("thread_id"),
            "author_label": detail.get("author_label"),
        }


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
