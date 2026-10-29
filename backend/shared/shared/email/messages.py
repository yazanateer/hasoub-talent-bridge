"""Value objects passed between an Owning_Service adapter, the renderer and a sender.

An adapter builds a ``PreparedMessage`` from data its service already owns; the
renderer turns it into a ``RenderedMessage``. Neither carries a user-facing
display string of its own: every such string comes from a template.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal, TypeGuard

Locale = Literal["en", "ar", "he"]
Direction = Literal["ltr", "rtl"]

SUPPORTED_LOCALES: tuple[Locale, ...] = ("en", "ar", "he")
DEFAULT_LOCALE: Locale = "en"
RTL_LOCALES: frozenset[Locale] = frozenset({"ar", "he"})


def is_supported_locale(value: object) -> TypeGuard[Locale]:
    return isinstance(value, str) and value in SUPPORTED_LOCALES


def resolve_locale(value: str | None) -> Locale:
    """Return ``value`` when it is a supported locale, else the Default_Locale ``en``."""
    return value if is_supported_locale(value) else DEFAULT_LOCALE


def direction_for(locale: Locale) -> Direction:
    return "rtl" if locale in RTL_LOCALES else "ltr"


@dataclass(frozen=True)
class PreparedMessage:
    # None only for an account-addressed trigger whose address could not be resolved.
    recipient_email: str | None
    template_id: str
    # Typed template data: placeholder name -> value. Values are embedded verbatim.
    data: Mapping[str, str]
    # Unvalidated recipient preference; the renderer falls back to DEFAULT_LOCALE.
    locale: str | None
    idempotency_key: str
    # Ties the send to the triggering event; must not contain a plaintext token.
    correlation_ref: str
    actor_id: str | None = None

    def __post_init__(self) -> None:
        # Copy into a read-only mapping so the frozen object is immutable in depth.
        object.__setattr__(self, "data", MappingProxyType(dict(self.data)))


@dataclass(frozen=True)
class RenderedMessage:
    recipient_email: str
    subject: str
    body: str
    locale: Locale
    direction: Direction
    idempotency_key: str
    correlation_ref: str
    actor_id: str | None = field(default=None)
