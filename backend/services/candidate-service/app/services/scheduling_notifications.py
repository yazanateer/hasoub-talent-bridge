"""Scheduling notifications: intents, template data and delivery.

The service layer collects ``NotificationIntent``s inside the transaction and
sends them only after commit (9.9). Template data is built by the factory
functions below from allow-listed scheduling facts only; none of them accepts a
Meeting_Outcome, so the write-up cannot reach a Template, an invitation or a
Delivery_Record by construction (7.5, 9.12). No display string is built here:
every user-facing text comes from a localized Template.
"""

import enum
import logging
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Protocol

from shared.email.engine import DeliveryEngine
from shared.email.errors import EmailCapabilityError
from shared.email.messages import Attachment, PreparedMessage
from shared.email.store import DeliveryStatus
from shared.email.templates import TemplateRenderer

from app.clients.identity import RecipientResolver, ResolvedRecipient
from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.services.invitation_builder import InvitationSpec, build_invitation
from app.services.invitations import InvitationEnvelope, render_invitation
from app.services.scheduling_rules import Notify, Recipient, iso_utc
from app.services.slots import SlotValue

logger = logging.getLogger(__name__)

# The organization name shown to a Candidate as the other party.
ORGANIZATION_NAME = "HasoubLabs"
# Frontend routes the email links point at.
CANDIDATE_SCHEDULING_PATH = "/candidate/scheduling"
ADMIN_RECORD_PATH = "/admin/candidates/{record_id}"
ABSENT_REASON = "-"


class NotificationKind(enum.StrEnum):
    """One Scheduling_Notification kind per event (9.2); the value is its Template id."""

    SLOT_PROPOSED = "slot_proposed"  # -> Candidate
    COUNTER_PROPOSED = "counter_proposed"  # -> owner Admin
    COUNTER_ACCEPTED = "counter_accepted"  # -> Candidate (carries the invitation)
    COUNTER_REJECTED = "counter_rejected"  # -> Candidate
    MEETING_CONFIRMED = "meeting_confirmed"  # -> both (carries the invitation)
    RESCHEDULE_REQUESTED = "reschedule_requested"  # -> owner Admin
    MEETING_RESCHEDULED = "meeting_rescheduled"  # -> both (carries the invitation)
    MEETING_CANCELLED = "meeting_cancelled"  # -> both (carries the CANCEL invitation)
    MEETING_REMINDER = "meeting_reminder"  # -> both


# Who receives each kind. A counter acceptance sends counter_accepted to the
# Candidate and meeting_confirmed to the admin, each with one invitation
# (design decision 5).
RECIPIENTS: Mapping[NotificationKind, frozenset[Recipient]] = MappingProxyType(
    {
        NotificationKind.SLOT_PROPOSED: frozenset({"candidate"}),
        NotificationKind.COUNTER_PROPOSED: frozenset({"admin"}),
        NotificationKind.COUNTER_ACCEPTED: frozenset({"candidate"}),
        NotificationKind.COUNTER_REJECTED: frozenset({"candidate"}),
        NotificationKind.MEETING_CONFIRMED: frozenset({"candidate", "admin"}),
        NotificationKind.RESCHEDULE_REQUESTED: frozenset({"admin"}),
        NotificationKind.MEETING_RESCHEDULED: frozenset({"candidate", "admin"}),
        NotificationKind.MEETING_CANCELLED: frozenset({"candidate", "admin"}),
        NotificationKind.MEETING_REMINDER: frozenset({"candidate", "admin"}),
    }
)
INVITATION_KINDS: frozenset[NotificationKind] = frozenset(
    {
        NotificationKind.COUNTER_ACCEPTED,
        NotificationKind.MEETING_CONFIRMED,
        NotificationKind.MEETING_RESCHEDULED,
        NotificationKind.MEETING_CANCELLED,
    }
)


@dataclass(frozen=True)
class NotificationIntent:
    kind: NotificationKind
    recipient_account_id: str
    recipient_role: Literal["candidate", "admin"]
    # The Scheduling_Request or Meeting the notification is about.
    entity_id: uuid.UUID
    # The action's timeline entry seq; the start instant (epoch seconds) for a Reminder.
    event_version: int
    # Allow-listed, already formatted Template data; never Internal_Content.
    data: Mapping[str, str]
    invitation: InvitationSpec | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "data", MappingProxyType(dict(self.data)))


def notification_key(intent: NotificationIntent) -> str:
    """Stable Idempotency_Key: equal exactly for the same kind, entity, recipient, version (9.6)."""
    return (
        f"sched:{intent.kind.value}:{intent.entity_id}:"
        f"{intent.recipient_account_id}:{intent.event_version}"
    )


# Template data factories (design "Template data conventions").


def iso_duration(minutes: int) -> str:
    """ISO 8601 duration, e.g. 30 -> PT30M, 90 -> PT1H30M, 60 -> PT1H."""
    hours, rest = divmod(minutes, 60)
    return "PT" + (f"{hours}H" if hours else "") + (f"{rest}M" if rest or not hours else "")


def slot_list(slots: Sequence[SlotValue]) -> str:
    """One slot per line: UTC instant and ISO duration."""
    return "\n".join(
        f"{iso_utc(slot.start)} ({iso_duration(slot.duration_minutes)})" for slot in slots
    )


def counterparty_for(role: Recipient, *, candidate_full_name: str) -> str:
    """The other party: the organization for a Candidate, the candidate for an admin."""
    return ORGANIZATION_NAME if role == "candidate" else candidate_full_name


def link_for(role: Recipient, *, base_url: str, record_id: uuid.UUID) -> str:
    path = (
        CANDIDATE_SCHEDULING_PATH
        if role == "candidate"
        else ADMIN_RECORD_PATH.format(record_id=record_id)
    )
    return base_url.rstrip("/") + path


def slots_data(*, counterparty: str, link: str, slots: Sequence[SlotValue]) -> dict[str, str]:
    """counter_proposed."""
    return {"counterparty": counterparty, "link": link, "slots": slot_list(slots)}


def proposal_data(
    *, counterparty: str, link: str, slots: Sequence[SlotValue], format_detail: str
) -> dict[str, str]:
    """slot_proposed: every Slot and the format detail (1.12)."""
    return {
        **slots_data(counterparty=counterparty, link=link, slots=slots),
        "format_details": format_detail,
    }


def meeting_data(
    *, counterparty: str, link: str, slot: SlotValue, format_detail: str
) -> dict[str, str]:
    """meeting_confirmed, counter_accepted, meeting_rescheduled, meeting_reminder (8.9)."""
    return {
        "counterparty": counterparty,
        "link": link,
        "start": iso_utc(slot.start),
        "duration": iso_duration(slot.duration_minutes),
        "format_details": format_detail,
    }


def reason_data(
    *, counterparty: str, link: str, start: SlotValue, reason: str | None
) -> dict[str, str]:
    """reschedule_requested and meeting_cancelled: the trimmed reason, or "-" (6.7)."""
    return {
        "counterparty": counterparty,
        "link": link,
        "start": iso_utc(start.start),
        "reason": reason or ABSENT_REASON,
    }


def plain_data(*, counterparty: str, link: str) -> dict[str, str]:
    """counter_rejected."""
    return {"counterparty": counterparty, "link": link}


@dataclass(frozen=True)
class NotificationContext:
    """Scheduling facts an action's notifications may carry; nothing else."""

    record_id: uuid.UUID
    candidate_account_id: str
    candidate_full_name: str
    admin_account_id: str
    entity_id: uuid.UUID
    event_version: int
    link_base_url: str
    # Slots offered (proposal or counter-proposal), when the action is about them.
    slots: tuple[SlotValue, ...] = ()
    # The Meeting's slot after the action (or its last slot, for a cancel).
    meeting_slot: SlotValue | None = None
    format_detail: str = ""
    reason: str | None = None
    invitation: InvitationSpec | None = None


def _data_for(kind: NotificationKind, role: Recipient, ctx: NotificationContext) -> dict[str, str]:
    counterparty = counterparty_for(role, candidate_full_name=ctx.candidate_full_name)
    link = link_for(role, base_url=ctx.link_base_url, record_id=ctx.record_id)
    if kind is NotificationKind.SLOT_PROPOSED:
        return proposal_data(
            counterparty=counterparty, link=link, slots=ctx.slots, format_detail=ctx.format_detail
        )
    if kind is NotificationKind.COUNTER_PROPOSED:
        return slots_data(counterparty=counterparty, link=link, slots=ctx.slots)
    if kind is NotificationKind.COUNTER_REJECTED:
        return plain_data(counterparty=counterparty, link=link)
    if ctx.meeting_slot is None:
        raise ValueError(f"{kind.value} needs the meeting slot")
    if kind in (NotificationKind.RESCHEDULE_REQUESTED, NotificationKind.MEETING_CANCELLED):
        return reason_data(
            counterparty=counterparty, link=link, start=ctx.meeting_slot, reason=ctx.reason
        )
    return meeting_data(
        counterparty=counterparty, link=link, slot=ctx.meeting_slot, format_detail=ctx.format_detail
    )


def build_intents(notify: Sequence[Notify], ctx: NotificationContext) -> list[NotificationIntent]:
    """One intent per (kind, recipient) the action's effects name."""
    intents: list[NotificationIntent] = []
    for item in notify:
        kind = NotificationKind(item.kind)
        if item.recipient not in RECIPIENTS[kind]:
            raise ValueError(f"{kind.value} is not sent to the {item.recipient}")
        account = (
            ctx.candidate_account_id if item.recipient == "candidate" else ctx.admin_account_id
        )
        intents.append(
            NotificationIntent(
                kind=kind,
                recipient_account_id=account,
                recipient_role=item.recipient,
                entity_id=ctx.entity_id,
                event_version=ctx.event_version,
                data=_data_for(kind, item.recipient, ctx),
                invitation=ctx.invitation if item.with_invitation else None,
            )
        )
    return intents


# Delivery.


@dataclass(frozen=True)
class NotificationReport:
    kind: NotificationKind
    recipient_role: Literal["candidate", "admin"]
    recipient_account_id: str
    delivered: bool


class SchedulingNotifier(Protocol):
    async def send(self, intents: Sequence[NotificationIntent]) -> list[NotificationReport]:
        """Deliver each intent independently; never raises for a delivery problem."""
        ...


class LoggingSchedulingNotifier:
    """NOTIFIER=logging: logs kind and ids only, so local development needs no provider."""

    async def send(self, intents: Sequence[NotificationIntent]) -> list[NotificationReport]:
        reports = []
        for intent in intents:
            logger.info(
                "scheduling notification %s for %s account %s (entity %s)",
                intent.kind.value,
                intent.recipient_role,
                intent.recipient_account_id,
                intent.entity_id,
            )
            reports.append(
                NotificationReport(
                    intent.kind, intent.recipient_role, intent.recipient_account_id, True
                )
            )
        return reports


class EmailSchedulingNotifier:
    """NOTIFIER=email: every message goes through the shared Email_Capability (9.1).

    Each intent is processed on its own, so a failure for one party never
    prevents the other (7.9, 7.10). An unresolved recipient is submitted without
    an address, which the engine records as a terminal ``Failed`` with no
    Send_Attempt (9.8). Nothing here raises into the caller, whose transaction
    has already committed (9.10).
    """

    def __init__(
        self,
        *,
        engine: DeliveryEngine,
        recipients: RecipientResolver,
        organizer_email: str,
        renderer: TemplateRenderer | None = None,
        clock: Clock = utcnow,
    ) -> None:
        self._engine = engine
        self._recipients = recipients
        self._organizer_email = organizer_email
        self._renderer = renderer if renderer is not None else TemplateRenderer()
        self._clock = clock

    async def send(self, intents: Sequence[NotificationIntent]) -> list[NotificationReport]:
        return [await self._send_one(intent) for intent in intents]

    async def _send_one(self, intent: NotificationIntent) -> NotificationReport:
        delivered = False
        try:
            recipient = await self._recipients.resolve(intent.recipient_account_id)
            prepared = PreparedMessage(
                recipient_email=recipient.email if recipient else None,
                template_id=intent.kind.value,
                data=intent.data,
                locale=recipient.locale if recipient else None,
                idempotency_key=notification_key(intent),
                correlation_ref=f"sched:{intent.kind.value}:{intent.entity_id}",
                attachments=self._attachments(intent, recipient),
            )
            state = await self._engine.submit(prepared)
            delivered = state.status in (DeliveryStatus.SENT, DeliveryStatus.ACCEPTED)
        except EmailCapabilityError as exc:
            logger.warning(
                "scheduling email %s for account %s not sent: %s",
                intent.kind.value,
                intent.recipient_account_id,
                exc,
            )
        except Exception:
            logger.exception(
                "scheduling email %s for account %s failed",
                intent.kind.value,
                intent.recipient_account_id,
            )
        return NotificationReport(
            intent.kind, intent.recipient_role, intent.recipient_account_id, delivered
        )

    def _attachments(
        self, intent: NotificationIntent, recipient: ResolvedRecipient | None
    ) -> tuple[Attachment, ...]:
        if intent.invitation is None or recipient is None:
            return ()
        invitation = build_invitation(
            intent.invitation,
            locale=recipient.locale,
            counterparty=intent.data["counterparty"],
            link=intent.data["link"],
            renderer=self._renderer,
        )
        # The ATTENDEE is the recipient only, never the other party.
        envelope = InvitationEnvelope(
            organizer_email=self._organizer_email,
            attendee_email=recipient.email,
            stamp=self._clock().replace(microsecond=0),
        )
        return (
            Attachment(
                filename="meeting.ics",
                media_type="text/calendar",
                content=render_invitation(invitation, envelope),
                parameters={"method": invitation.method.value, "charset": "utf-8"},
            ),
        )


class PendingNotifications:
    """Intents collected by a committed action; ``send`` runs once and never raises."""

    def __init__(
        self, notifier: SchedulingNotifier, intents: Sequence[NotificationIntent] = ()
    ) -> None:
        self._notifier = notifier
        self._intents = tuple(intents)
        self._reports: list[NotificationReport] | None = None

    @property
    def intents(self) -> tuple[NotificationIntent, ...]:
        return self._intents

    async def send(self) -> list[NotificationReport]:
        if self._reports is not None:
            return self._reports
        self._reports = []
        try:
            self._reports = await self._notifier.send(self._intents)
        except Exception:
            logger.exception("scheduling notifications failed")
        return self._reports

    def delivered_to(self, role: Literal["candidate", "admin"]) -> bool:
        """Whether every message to ``role`` was delivered; call after ``send``."""
        reports = [r for r in self._reports or [] if r.recipient_role == role]
        return bool(reports) and all(r.delivered for r in reports)


KNOWN_NOTIFIERS = ("logging", "email")


def build_scheduling_notifier(
    settings: Settings, *, engine: DeliveryEngine, recipients: RecipientResolver
) -> SchedulingNotifier:
    """Selected by the same NOTIFIER setting as the decline notifier (9.11)."""
    if settings.notifier == "logging":
        return LoggingSchedulingNotifier()
    if settings.notifier == "email":
        return EmailSchedulingNotifier(
            engine=engine,
            recipients=recipients,
            organizer_email=settings.scheduling_organizer_email,
        )
    raise ValueError(
        f"Unknown NOTIFIER {settings.notifier!r}; supported: {', '.join(KNOWN_NOTIFIERS)}"
    )
