"""Localized template registry and renderer.

Each template lives in ``templates/<template_id>/<locale>.txt``: the first line is
the subject, then one blank line, then the body. Both are ``string.Template``
text; placeholders are filled from the PreparedMessage's typed data in a single
pass, so a value is embedded verbatim and never re-interpreted as a template.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from string import Template
from types import MappingProxyType

from .errors import EmailValidationError, TemplateDataError, UnknownTemplateError
from .messages import (
    SUPPORTED_LOCALES,
    Locale,
    PreparedMessage,
    RenderedMessage,
    direction_for,
    resolve_locale,
)

TEMPLATE_DIR = Path(__file__).with_name("templates")

# The templates this spec registers; later specs add theirs here with assets.
TEMPLATE_IDS = ("verification", "password_reset", "candidate_decline")


@dataclass(frozen=True)
class LocalizedTemplate:
    subject: Template
    body: Template

    @property
    def placeholders(self) -> frozenset[str]:
        return frozenset(self.subject.get_identifiers()) | frozenset(self.body.get_identifiers())


class TemplateRegistry:
    def __init__(self, templates: Mapping[str, Mapping[Locale, LocalizedTemplate]]) -> None:
        for template_id, by_locale in templates.items():
            missing = [loc for loc in SUPPORTED_LOCALES if loc not in by_locale]
            if missing:
                raise ValueError(f"template {template_id!r} has no {', '.join(missing)} content")
        self._templates = MappingProxyType(dict(templates))

    @classmethod
    def from_directory(cls, root: Path, template_ids: tuple[str, ...]) -> "TemplateRegistry":
        templates: dict[str, dict[Locale, LocalizedTemplate]] = {}
        for template_id in template_ids:
            templates[template_id] = {
                locale: _load(root / template_id / f"{locale}.txt") for locale in SUPPORTED_LOCALES
            }
        return cls(templates)

    @property
    def template_ids(self) -> frozenset[str]:
        return frozenset(self._templates)

    def get(self, template_id: str, locale: Locale) -> LocalizedTemplate:
        by_locale = self._templates.get(template_id)
        if by_locale is None:
            raise UnknownTemplateError(template_id)
        return by_locale[locale]


def _load(path: Path) -> LocalizedTemplate:
    subject, separator, body = path.read_text(encoding="utf-8").partition("\n\n")
    if not separator or not subject.strip() or "\n" in subject:
        raise ValueError(f"{path}: expected a one-line subject, a blank line, then the body")
    return LocalizedTemplate(subject=Template(subject.strip()), body=Template(body))


@lru_cache
def default_registry() -> TemplateRegistry:
    return TemplateRegistry.from_directory(TEMPLATE_DIR, TEMPLATE_IDS)


class TemplateRenderer:
    def __init__(self, registry: TemplateRegistry | None = None) -> None:
        self._registry = registry if registry is not None else default_registry()

    @property
    def registry(self) -> TemplateRegistry:
        return self._registry

    def render(self, prepared: PreparedMessage) -> RenderedMessage:
        """Render ``prepared`` in its locale, falling back to the Default_Locale ``en``.

        Raises UnknownTemplateError for an unregistered id, TemplateDataError when
        the data lacks a placeholder value or would break the subject line, and
        EmailValidationError when there is no recipient address.
        """
        locale = resolve_locale(prepared.locale)
        template = self._registry.get(prepared.template_id, locale)
        if not prepared.recipient_email:
            raise EmailValidationError(["recipient_email"])
        missing = sorted(template.placeholders - prepared.data.keys())
        if missing:
            raise TemplateDataError(
                f"template {prepared.template_id!r} needs data for: {', '.join(missing)}"
            )
        subject = template.subject.substitute(prepared.data)
        if "\r" in subject or "\n" in subject:
            raise TemplateDataError(f"template {prepared.template_id!r} subject has a line break")
        return RenderedMessage(
            recipient_email=prepared.recipient_email,
            subject=subject,
            body=template.body.substitute(prepared.data),
            locale=locale,
            direction=direction_for(locale),
            idempotency_key=prepared.idempotency_key,
            correlation_ref=prepared.correlation_ref,
            actor_id=prepared.actor_id,
        )
