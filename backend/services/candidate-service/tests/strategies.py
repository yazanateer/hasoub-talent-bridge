"""Hypothesis strategies shared by the candidate-file-and-admin-notes tests."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from hypothesis import strategies as st

from app.models.enums import TimelineEventType, ViewType

# Letters from each script the Platform supports (Requirement 16.7).
_ENGLISH = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,;:!?-'"
_ARABIC = "ابتثجحخدذرزسشصضطظعغفقكلمنهوي٠١٢٣٤٥٦٧٨٩ ،؛؟"
_HEBREW = "אבגדהוזחטיכלמנסעפצקרשתךםןףץ ,.?"
_WHITESPACE = " \t\n\r "

english_text = st.text(alphabet=_ENGLISH, min_size=1, max_size=200)
arabic_text = st.text(alphabet=_ARABIC, min_size=1, max_size=200)
hebrew_text = st.text(alphabet=_HEBREW, min_size=1, max_size=200)
mixed_direction_text = st.lists(
    st.one_of(english_text, arabic_text, hebrew_text), min_size=2, max_size=5
).map(" ".join)

_padding = st.text(alphabet=_WHITESPACE, max_size=5)


@st.composite
def note_bodies(draw: st.DrawFn) -> str:
    """A note body in English, Arabic, Hebrew or mixed direction, whitespace-padded.

    Always has at least one non-whitespace character, and at most 5000 after trimming.
    """
    core = draw(st.one_of(english_text, arabic_text, hebrew_text, mixed_direction_text))
    core = core.strip() or "x"
    return draw(_padding) + core[:5000] + draw(_padding)


# Any body string at all, including empty, whitespace-only and over-long ones.
raw_note_bodies = st.one_of(
    note_bodies(),
    st.text(alphabet=_WHITESPACE, max_size=10),
    st.text(min_size=4990, max_size=5010, alphabet=_ENGLISH),
)

# Tier values as a client might send them: the two valid ones and anything else.
raw_tiers = st.one_of(
    st.sampled_from(["AI_Usable", "Human_Only"]),
    st.none(),
    st.text(max_size=20),
)


def unique_markers() -> st.SearchStrategy[str]:
    """A body that cannot collide with any fixture text, for leak searches."""
    return st.uuids().map(lambda u: f"MARKER-{u.hex}")


# Every enumerated event type plus arbitrary strings outside the enumeration (4.6).
event_type_values = st.one_of(
    st.sampled_from([t.value for t in TimelineEventType]),
    st.text(min_size=1, max_size=40).filter(
        lambda s: s not in {t.value for t in TimelineEventType}
    ),
)


@dataclass(frozen=True)
class FaultSchedule:
    """Which seams fail on the first erasure attempt; retries then run fault-free."""

    storage_delete: bool
    local_transaction: bool
    ai_matching: bool


fault_schedules = st.builds(
    FaultSchedule,
    storage_delete=st.booleans(),
    local_transaction=st.booleans(),
    ai_matching=st.booleans(),
)


@dataclass(frozen=True)
class AuditedRequest:
    """One admin read in an audit-model sequence; ``allowed=False`` is a rejected caller."""

    view_type: ViewType
    allowed: bool


audited_request_sequences = st.lists(
    st.builds(AuditedRequest, view_type=st.sampled_from(list(ViewType)), allowed=st.booleans()),
    max_size=12,
)

_BASE = datetime(2026, 1, 1, tzinfo=UTC)


@st.composite
def cooling_clocks(draw: st.DrawFn, cooling_period: timedelta) -> tuple[datetime, datetime]:
    """A ``(declined_at, now)`` pair clustered around the end of the cooling period."""
    declined_at = _BASE + timedelta(days=draw(st.integers(min_value=0, max_value=365)))
    offset = timedelta(seconds=draw(st.integers(min_value=-86_400 * 3, max_value=86_400 * 3)))
    return declined_at, declined_at + cooling_period + offset
