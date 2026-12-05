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
    Direction,
    Locale,
    PreparedMessage,
    RenderedMessage,
    direction_for,
    resolve_locale,
)

TEMPLATE_DIR = Path(__file__).with_name("templates")

# The templates each spec registers; later specs add theirs here with assets.
TEMPLATE_IDS = (
    "verification",
    "password_reset",
    # google-sign-in: Google sign-in was added to an existing Account. No Google
    # account id; the time and the reset link only.
    "sign_in_method_added",
    "candidate_decline",
    # one-on-one-scheduling. calendar_event* hold a calendar title and description.
    "slot_proposed",
    "counter_proposed",
    "counter_accepted",
    "counter_rejected",
    "meeting_confirmed",
    "reschedule_requested",
    "meeting_rescheduled",
    "meeting_cancelled",
    "meeting_reminder",
    "calendar_event",
    "calendar_event_cancelled",
    # candidate-file-and-admin-notes. No personal data; needs no template data.
    "candidate_erasure_completed",
    # referrers-and-jobs: the HL approval decision on a Referrer_Profile.
    "referrer_approved",
    "referrer_declined",
    # applications-external-flow: the nudge after a quiet period in Submitted.
    "application_nudge",
    # threads: one Immediate template per Author_Label, so the label is localized
    # by the Template, and the Digest. No Message body; the Thread_Subject appears
    # in the body only, never in the subject line.
    "thread_message_from_hl",
    "thread_message_from_candidate",
    "thread_message_from_referrer",
    "thread_digest",
    # job-alerts: one daily email listing new Recommended jobs. The notifier renders
    # the job list into ${jobs}; no score, no note, nothing about another candidate.
    "job_alert",
    # referral-requests: HL review needed, a request forwarded to its Referrer, and
    # the Candidate's outcome. No Candidate name or address, no referral link and no
    # Referrer identity; the Declined text is the same whichever Role declined. The
    # *_no_job variants are used when the Job_Read_Contract is unavailable.
    "referral_request_created",
    "referral_request_forwarded",
    "referral_request_referred",
    "referral_request_referred_no_job",
    "referral_request_declined",
    "referral_request_declined_no_job",
)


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


@dataclass(frozen=True)
class RenderedText:
    """A template rendered without a recipient, e.g. a calendar event title and text."""

    subject: str
    body: str
    locale: Locale
    direction: Direction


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
        if not prepared.recipient_email:
            # Resolve the template first so an unknown id is reported as such.
            self._registry.get(prepared.template_id, resolve_locale(prepared.locale))
            raise EmailValidationError(["recipient_email"])
        text = self.render_text(prepared.template_id, prepared.locale, prepared.data)
        return RenderedMessage(
            recipient_email=prepared.recipient_email,
            subject=text.subject,
            body=text.body,
            locale=text.locale,
            direction=text.direction,
            idempotency_key=prepared.idempotency_key,
            correlation_ref=prepared.correlation_ref,
            actor_id=prepared.actor_id,
            # Passed through unchanged; validated by the engine before any attempt.
            attachments=prepared.attachments,
        )

    def render_text(
        self, template_id: str, locale: str | None, data: Mapping[str, str]
    ) -> RenderedText:
        """Render ``template_id`` without a recipient, with the same locale fallback.

        Raises UnknownTemplateError and TemplateDataError exactly as ``render`` does.
        """
        resolved = resolve_locale(locale)
        template = self._registry.get(template_id, resolved)
        missing = sorted(template.placeholders - data.keys())
        if missing:
            raise TemplateDataError(
                f"template {template_id!r} needs data for: {', '.join(missing)}"
            )
        subject = template.subject.substitute(data)
        if "\r" in subject or "\n" in subject:
            raise TemplateDataError(f"template {template_id!r} subject has a line break")
        return RenderedText(
            subject=subject,
            body=template.body.substitute(data),
            locale=resolved,
            direction=direction_for(resolved),
        )
