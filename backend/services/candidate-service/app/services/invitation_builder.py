"""Builds the Calendar_Invitation for one recipient of a Meeting event. Pure.

The title and description come from the localized ``calendar_event`` /
``calendar_event_cancelled`` Templates in the recipient's locale (7.4). The
inputs are scheduling facts only; there is no parameter through which an
Outcome_Write_Up or other Internal_Content could reach an invitation (7.5).
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from shared.email.templates import TemplateRenderer

from app.models.enums import MeetingFormat
from app.services.invitations import CalendarInvitation, CalendarMethod, meeting_uid

CALENDAR_TEMPLATES: Mapping[CalendarMethod, str] = {
    CalendarMethod.REQUEST: "calendar_event",
    CalendarMethod.CANCEL: "calendar_event_cancelled",
}


@dataclass(frozen=True)
class InvitationSpec:
    """What a notification needs to attach the Meeting's invitation."""

    meeting_id: uuid.UUID
    method: CalendarMethod
    # The sequence of this invitation: 0 when confirmed, +1 per later change (7.1-7.3).
    sequence: int
    start: datetime
    duration_minutes: int
    format_kind: MeetingFormat
    format_detail: str

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=self.duration_minutes)


def build_invitation(
    spec: InvitationSpec,
    *,
    locale: str | None,
    counterparty: str,
    link: str,
    renderer: TemplateRenderer,
) -> CalendarInvitation:
    text = renderer.render_text(
        CALENDAR_TEMPLATES[spec.method],
        locale,
        {"counterparty": counterparty, "format_details": spec.format_detail, "link": link},
    )
    return CalendarInvitation(
        method=spec.method,
        uid=meeting_uid(spec.meeting_id),
        sequence=spec.sequence,
        start=spec.start.replace(microsecond=0),
        end=spec.end.replace(microsecond=0),
        title=text.subject,
        description=text.body,
        format_kind=spec.format_kind.value,
        format_detail=spec.format_detail,
    )
