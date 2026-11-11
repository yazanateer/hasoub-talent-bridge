"""Slot, Meeting_Format and free-text validation for one-on-one scheduling.

Pure: no FastAPI, no SQLAlchemy. Every validator reports **every** offending
field as a path (``slots``, ``slots[2].start``, ``format.detail``, ...) so one
response names them all (Requirements 1.5, 4.4, 10.7).
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit

from app.models.enums import MeetingFormat, OutcomeDecision
from app.services.errors import ValidationFailed

MIN_PROPOSAL_SLOTS, MAX_SLOTS = 2, 5
MIN_COUNTER_SLOTS = 1
# A proposed or counter-proposed Slot starts at least 60 minutes after submission (1.3, 4.1).
MIN_LEAD = timedelta(minutes=60)
# A Slot can be selected or accepted only if it starts at least 1 hour ahead (3.1, 4.6).
SELECT_LEAD = timedelta(hours=1)
MIN_DURATION_MIN, MAX_DURATION_MIN = 15, 120

MAX_VIDEO_LINK_LENGTH = 2048
MIN_PHONE_LENGTH, MAX_PHONE_LENGTH = 7, 20
MAX_ADDRESS_LENGTH = 300
MAX_REASON_LENGTH = 500
MAX_WRITE_UP_LENGTH = 10_000
MAX_DECLINE_MESSAGE_LENGTH = 2000

_PHONE_RE = re.compile(r"^\+?\d+$")
# C0 control characters other than LF, and DEL; free text may carry line breaks only.
_CONTROL_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")

FormatKind = Literal["video", "phone", "in_person"]


@dataclass(frozen=True)
class FieldProblem:
    path: str
    code: str


@dataclass(frozen=True)
class SlotValue:
    # Timezone-aware, UTC, whole minutes (see normalize_start).
    start: datetime
    duration_minutes: int

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=self.duration_minutes)


@dataclass(frozen=True)
class FormatValue:
    kind: MeetingFormat
    detail: str


@dataclass(frozen=True)
class OutcomeInput:
    decision: OutcomeDecision
    write_up: str
    decline_message: str | None


def normalize_start(value: datetime) -> datetime:
    """The same instant in UTC with seconds and microseconds dropped; naive is refused."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("a slot start must carry a UTC offset")
    return value.astimezone(UTC).replace(second=0, microsecond=0)


def raise_if_problems(problems: Iterable[FieldProblem]) -> None:
    """Raise one ValidationFailed naming every offending path, in report order."""
    paths = list(dict.fromkeys(problem.path for problem in problems))
    if paths:
        raise ValidationFailed("One or more submitted fields are invalid.", fields=paths)


def validate_slot_set(
    slots: Sequence[SlotValue], *, now: datetime, min_count: int, max_count: int = MAX_SLOTS
) -> list[FieldProblem]:
    """Every problem with a proposal (min 2) or counter-proposal (min 1); [] when valid.

    Intervals are half-open, so back-to-back Slots do not overlap.
    """
    problems: list[FieldProblem] = []
    if not min_count <= len(slots) <= max_count:
        problems.append(FieldProblem("slots", "count"))
    earliest = now + MIN_LEAD
    for index, slot in enumerate(slots):
        if slot.start < earliest:
            problems.append(FieldProblem(f"slots[{index}].start", "too_soon"))
        if not MIN_DURATION_MIN <= slot.duration_minutes <= MAX_DURATION_MIN:
            problems.append(FieldProblem(f"slots[{index}].duration_minutes", "duration"))
    for index, slot in enumerate(slots):
        for other_index, other in enumerate(slots):
            if other_index == index:
                continue
            if slot.start == other.start:
                problems.append(FieldProblem(f"slots[{index}].start", "duplicate_start"))
                break
            if slot.start < other.end and other.start < slot.end:
                problems.append(FieldProblem(f"slots[{index}].start", "overlap"))
                break
    return problems


def is_selectable(slot: SlotValue, *, now: datetime) -> bool:
    """A Slot may be selected or accepted only if it starts at least 1 hour from now."""
    return slot.start >= now + SELECT_LEAD


def _has_control(value: str) -> bool:
    return _CONTROL_RE.search(value) is not None


def _valid_video_link(detail: str) -> bool:
    if not 1 <= len(detail) <= MAX_VIDEO_LINK_LENGTH or detail != detail.strip():
        return False
    if any(char.isspace() for char in detail) or _has_control(detail):
        return False
    try:
        parts = urlsplit(detail)
        hostname = parts.hostname
    except ValueError:
        return False
    return parts.scheme == "https" and bool(hostname)


def validate_format(kind: str, detail: str) -> list[FieldProblem]:
    """Exactly one Meeting_Format with a valid detail (1.4); [] when valid."""
    try:
        parsed = MeetingFormat(kind)
    except ValueError:
        return [FieldProblem("format.kind", "unknown")]
    if parsed is MeetingFormat.VIDEO:
        valid = _valid_video_link(detail)
    elif parsed is MeetingFormat.PHONE:
        valid = (
            MIN_PHONE_LENGTH <= len(detail) <= MAX_PHONE_LENGTH
            and _PHONE_RE.match(detail) is not None
        )
    else:
        address = _normalize_text(detail)
        valid = 1 <= len(address) <= MAX_ADDRESS_LENGTH and not _has_control(address)
    return [] if valid else [FieldProblem("format.detail", "invalid")]


def format_value(kind: str, detail: str) -> FormatValue:
    """The stored form of a validated Meeting_Format: an address is kept trimmed."""
    parsed = MeetingFormat(kind)
    if parsed is MeetingFormat.IN_PERSON:
        detail = _normalize_text(detail)
    return FormatValue(kind=parsed, detail=detail)


def _normalize_text(raw: str) -> str:
    # Line breaks are kept as LF only; leading and trailing whitespace is trimmed.
    return raw.replace("\r\n", "\n").replace("\r", "\n").strip()


def normalize_reason(raw: str | None, *, max_len: int = MAX_REASON_LENGTH) -> str | None:
    """Trimmed reason, or None when absent or blank; too long or control text is rejected."""
    if raw is None:
        return None
    reason = _normalize_text(raw)
    if len(reason) > max_len or _has_control(reason):
        raise ValidationFailed(f"The reason must be at most {max_len} characters.", field="reason")
    return reason or None


def validate_outcome(
    decision: str, write_up: str, decline_message: str | None
) -> tuple[OutcomeInput | None, list[FieldProblem]]:
    """Validate a Meeting_Outcome submission (10.1, 10.7).

    Returns the normalized input, or None with every offending field.
    """
    problems: list[FieldProblem] = []
    parsed: OutcomeDecision | None
    try:
        parsed = OutcomeDecision(decision)
    except ValueError:
        parsed = None
        problems.append(FieldProblem("decision", "unknown"))
    text = _normalize_text(write_up)
    if not 1 <= len(text) <= MAX_WRITE_UP_LENGTH or _has_control(text):
        problems.append(FieldProblem("write_up", "length"))
    message = _normalize_text(decline_message) if decline_message is not None else None
    if parsed is OutcomeDecision.DECLINE and (
        not message or len(message) > MAX_DECLINE_MESSAGE_LENGTH or _has_control(message)
    ):
        problems.append(FieldProblem("decline_message", "required"))
    if problems or parsed is None:
        return None, problems
    return (
        OutcomeInput(
            decision=parsed,
            write_up=text,
            decline_message=message if parsed is OutcomeDecision.DECLINE else None,
        ),
        [],
    )
