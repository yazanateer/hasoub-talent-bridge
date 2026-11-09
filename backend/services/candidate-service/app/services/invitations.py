"""Calendar_Invitation printer and parser: the RFC 5545 subset this feature emits.

Pure and dependency-free. ``render_invitation`` and ``parse_invitation`` are a
matched pair: for any valid ``CalendarInvitation`` x and envelope e,
``parse_invitation(render_invitation(x, e)) == x`` and rendering that result
again with e yields the same bytes (Requirement 7.6).

Output rules: CRLF line endings; lines folded at 75 octets on UTF-8 character
boundaries; TEXT values escape backslash, semicolon, comma and newline; times as
``YYYYMMDDTHHMMSSZ``; one VEVENT. Titles and descriptions come from localized
Templates, never from literals here (7.4).
"""

import enum
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, get_args

FormatKind = Literal["video", "phone", "in_person"]
FORMAT_KINDS: frozenset[str] = frozenset(get_args(FormatKind))

PRODID = "-//HasoubLabs//Hasoub Talent Bridge//EN"
UID_DOMAIN = "hasoub-talent-bridge"
MAX_LINE_OCTETS = 75
_CRLF = b"\r\n"
_TIME_FORMAT = "%Y%m%dT%H%M%SZ"
_TIME_RE = re.compile(r"^\d{8}T\d{6}Z$")
# C0 control characters (LF included) and DEL; TEXT values may hold LF only.
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class InvalidInvitation(ValueError):
    """The bytes are not a Calendar_Invitation this module can read."""


class CalendarMethod(enum.StrEnum):
    REQUEST = "REQUEST"
    CANCEL = "CANCEL"


def _check_text(name: str, value: str, *, multiline: bool) -> None:
    if _CONTROL_RE.search(value.replace("\n", "") if multiline else value):
        raise ValueError(f"{name} contains a control character")


@dataclass(frozen=True)
class CalendarInvitation:
    """Everything that makes two invitations "equivalent" (Requirement 7.6)."""

    method: CalendarMethod
    uid: str
    sequence: int
    start: datetime
    end: datetime
    title: str
    description: str
    format_kind: FormatKind
    format_detail: str

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise ValueError("sequence must be at least 0")
        for name in ("start", "end"):
            value: datetime = getattr(self, name)
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} must be timezone-aware")
            if value.microsecond:
                raise ValueError(f"{name} must be whole seconds")
            object.__setattr__(self, name, value.astimezone(UTC))
        if self.end <= self.start:
            raise ValueError("end must be after start")
        if self.format_kind not in FORMAT_KINDS:
            raise ValueError("unknown format kind")
        if not self.uid:
            raise ValueError("uid must not be empty")
        _check_text("uid", self.uid, multiline=False)
        _check_text("title", self.title, multiline=False)
        _check_text("description", self.description, multiline=True)
        _check_text("format_detail", self.format_detail, multiline=True)


@dataclass(frozen=True)
class InvitationEnvelope:
    """Per-recipient addressing; not part of equivalence."""

    organizer_email: str
    # The recipient only; never the other party.
    attendee_email: str
    stamp: datetime


def meeting_uid(meeting_id: uuid.UUID) -> str:
    """The event UID of a Meeting; stable across confirm, reschedule and cancel (7.4)."""
    return f"{meeting_id}@{UID_DOMAIN}"


def _escape(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return escaped.replace("\n", "\\n")


def _unescape(value: str) -> str:
    out: list[str] = []
    chars = iter(value)
    for char in chars:
        if char != "\\":
            out.append(char)
            continue
        escaped = next(chars, None)
        if escaped in ("\\", ";", ","):
            out.append(escaped)
        elif escaped in ("n", "N"):
            out.append("\n")
        else:
            raise InvalidInvitation("invalid TEXT escape")
    return "".join(out)


def _format_time(value: datetime) -> str:
    return value.astimezone(UTC).strftime(_TIME_FORMAT)


def _parse_time(value: str) -> datetime:
    if not _TIME_RE.match(value):
        raise InvalidInvitation("times must be UTC (YYYYMMDDTHHMMSSZ)")
    try:
        return datetime.strptime(value, _TIME_FORMAT).replace(tzinfo=UTC)
    except ValueError as exc:
        raise InvalidInvitation("invalid time") from exc


def _fold(line: str) -> bytes:
    """Fold one content line at 75 octets without splitting a UTF-8 character."""
    chunks: list[bytes] = []
    current = b""
    limit = MAX_LINE_OCTETS
    for char in line:
        encoded = char.encode("utf-8")
        if len(current) + len(encoded) > limit:
            chunks.append(current)
            # A continuation line starts with one space, which counts toward 75.
            current = b" "
            limit = MAX_LINE_OCTETS
        current += encoded
    chunks.append(current)
    return _CRLF.join(chunks)


def render_invitation(inv: CalendarInvitation, envelope: InvitationEnvelope) -> bytes:
    status = "CANCELLED" if inv.method is CalendarMethod.CANCEL else "CONFIRMED"
    lines = [
        "BEGIN:VCALENDAR",
        f"PRODID:{PRODID}",
        "VERSION:2.0",
        "CALSCALE:GREGORIAN",
        f"METHOD:{inv.method.value}",
        "BEGIN:VEVENT",
        f"UID:{_escape(inv.uid)}",
        f"SEQUENCE:{inv.sequence}",
        f"DTSTAMP:{_format_time(envelope.stamp)}",
        f"DTSTART:{_format_time(inv.start)}",
        f"DTEND:{_format_time(inv.end)}",
        f"SUMMARY:{_escape(inv.title)}",
        f"DESCRIPTION:{_escape(inv.description)}",
        f"LOCATION:{_escape(inv.format_detail)}",
        f"X-HASOUB-FORMAT:{_escape(inv.format_kind)}",
        f"ORGANIZER:mailto:{envelope.organizer_email}",
        f"ATTENDEE;ROLE=REQ-PARTICIPANT:mailto:{envelope.attendee_email}",
        f"STATUS:{status}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return b"".join(_fold(line) + _CRLF for line in lines)


def _content_lines(data: bytes) -> list[str]:
    if not data.endswith(_CRLF):
        raise InvalidInvitation("content must end with CRLF")
    physical = data[: -len(_CRLF)].split(_CRLF)
    logical: list[bytes] = []
    for line in physical:
        if line[:1] in (b" ", b"\t"):
            if not logical:
                raise InvalidInvitation("continuation before the first line")
            logical[-1] += line[1:]
        else:
            logical.append(line)
    try:
        decoded = [line.decode("utf-8") for line in logical]
    except UnicodeDecodeError as exc:
        raise InvalidInvitation("content is not UTF-8") from exc
    if any("\r" in line or "\n" in line for line in decoded):
        raise InvalidInvitation("bare CR or LF in content")
    return decoded


def _split(line: str) -> tuple[str, str]:
    """(property name, value); parameters are read and discarded."""
    in_quotes = False
    for index, char in enumerate(line):
        if char == '"':
            in_quotes = not in_quotes
        elif char == ":" and not in_quotes:
            name = line[:index].split(";", 1)[0].upper()
            if not name:
                break
            return name, line[index + 1 :]
    raise InvalidInvitation("a content line has no property name or value")


def parse_invitation(data: bytes) -> CalendarInvitation:
    lines = [_split(line) for line in _content_lines(data)]
    if not lines or lines[0] != ("BEGIN", "VCALENDAR") or lines[-1] != ("END", "VCALENDAR"):
        raise InvalidInvitation("expected one VCALENDAR")
    calendar: dict[str, str] = {}
    event: dict[str, str] = {}
    events = 0
    target = calendar
    for name, value in lines[1:-1]:
        if (name, value) == ("BEGIN", "VEVENT"):
            if target is event or events:
                raise InvalidInvitation("expected exactly one VEVENT")
            events += 1
            target = event
        elif (name, value) == ("END", "VEVENT"):
            if target is not event:
                raise InvalidInvitation("unbalanced VEVENT")
            target = calendar
        elif name in ("BEGIN", "END"):
            raise InvalidInvitation("unexpected component")
        elif name in target:
            raise InvalidInvitation(f"duplicate {name}")
        else:
            target[name] = value
    if events != 1 or target is event:
        raise InvalidInvitation("expected exactly one VEVENT")
    required = ("UID", "SEQUENCE", "DTSTART", "DTEND", "SUMMARY", "DESCRIPTION", "LOCATION")
    missing = [name for name in (*required, "X-HASOUB-FORMAT") if name not in event]
    if "METHOD" not in calendar or missing:
        raise InvalidInvitation("missing required properties")
    try:
        method = CalendarMethod(calendar["METHOD"])
        sequence_text = event["SEQUENCE"]
        if not sequence_text.isdigit():
            raise ValueError("sequence")
        format_kind = _unescape(event["X-HASOUB-FORMAT"])
        if format_kind not in FORMAT_KINDS:
            raise ValueError("format kind")
        return CalendarInvitation(
            method=method,
            uid=_unescape(event["UID"]),
            sequence=int(sequence_text),
            start=_parse_time(event["DTSTART"]),
            end=_parse_time(event["DTEND"]),
            title=_unescape(event["SUMMARY"]),
            description=_unescape(event["DESCRIPTION"]),
            format_kind=format_kind,  # type: ignore[arg-type]  # checked against FORMAT_KINDS
            format_detail=_unescape(event["LOCATION"]),
        )
    except InvalidInvitation:
        raise
    except ValueError as exc:
        raise InvalidInvitation("invalid property value") from exc
