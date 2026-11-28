"""The Job_Alert email (job-alerts design "Email: JobAlertNotifier"; requirement 3).

A thin adapter, like the other services' notifiers: it builds the ``job_alert``
template data from data this service already holds and submits it to the shared
Email_Capability. The email is plain text (3.2 and NFR 3.2 as amended 2026-11-28).

What reaches the template is exactly the job list, the "N more" line and three
links. Each job is its title, company, location or the remote label, its band
label and its link (3.1): no score (3.6), no note, write-up or assessment, and
nothing about another candidate (3.5). The fixed text, including the sentence
that the band is a guide and not a promise (3.3), is the template's.

Logs carry the account identifier and counts only, never an address (NFR 2.2).
"""

import hashlib
import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from shared.email.engine import DeliveryEngine
from shared.email.errors import EmailCapabilityError
from shared.email.messages import PreparedMessage
from shared.email.store import DeliveryStatus

from app.clients.identity import Contact
from app.models.matching_enums import Band
from app.services.job_alert_token import sign_stop_token
from app.services.model_client import Lang, load_templates, resolve_language

logger = logging.getLogger(__name__)

TEMPLATE_ID = "job_alert"
MATCHES_PATH = "/candidate/matches"
SETTINGS_PATH = "/account"
STOP_PATH = "/job-alerts/stop"
JOB_PATH = "/candidate/jobs/{job_id}"
REMOTE = "remote"
# email_delivery.idempotency_key is 64 characters.
_KEY_LENGTH = 64
_LABELS_FILE = Path(__file__).resolve().parents[1] / "data" / "job_alert.json"

Clock = Callable[[], datetime]


@dataclass(frozen=True)
class AlertJob:
    """One job as the email shows it (3.1). There is deliberately no score field."""

    job_id: str
    title: str
    company_name: str
    location: str | None
    remote: str | None
    band: Band


def alert_key(account_identifier: str, business_date: date) -> str:
    """The idempotency key of one Job_Alert: one per account per business day (2.1, 5.3)."""
    key = f"job-alert:{business_date.isoformat()}:{account_identifier}"
    if len(key) <= _KEY_LENGTH:
        return key
    digest = hashlib.sha256(account_identifier.encode("utf-8")).hexdigest()[:32]
    return f"job-alert:{business_date.isoformat()}:{digest}"


@lru_cache
def _labels(language: Lang) -> dict[str, str]:
    all_labels: dict[str, dict[str, str]] = json.loads(_LABELS_FILE.read_text("utf-8"))
    return all_labels[language]


def _one_line(value: str) -> str:
    """A value on one line: an embedded break would split the job's block."""
    return " ".join(value.split())


def render_jobs(
    jobs: Sequence[AlertJob], more_count: int, language: Lang, base_url: str
) -> dict[str, str]:
    """The ``jobs`` and ``more`` values: one block per job, then the "N more" line."""
    labels = _labels(language)
    bands: dict[str, str] = load_templates(language)["bands"]
    blocks: list[str] = []
    for job in jobs:
        place = labels["remote"] if job.remote == REMOTE else _one_line(job.location or "")
        lines = [_one_line(job.title), _one_line(job.company_name)]
        if place:
            lines.append(place)
        lines.append(labels["band_line"].format(band=bands[job.band.value]))
        lines.append(base_url + JOB_PATH.format(job_id=quote(job.job_id, safe="")))
        blocks.append("\n".join(lines) + "\n")
    more = labels["more_line"].format(count=more_count) + "\n" if more_count > 0 else ""
    return {"jobs": "\n".join(blocks), "more": "\n" + more if more else ""}


class JobAlertNotifier:
    def __init__(
        self,
        engine: DeliveryEngine,
        *,
        link_base_url: str,
        link_secret: str,
        link_ttl_days: int,
        clock: Clock = lambda: datetime.now(UTC),
    ) -> None:
        self._engine = engine
        self._base = link_base_url.rstrip("/")
        self._secret = link_secret
        self._ttl_days = link_ttl_days
        self._clock = clock

    def prepare(
        self,
        *,
        account_identifier: str,
        business_date: date,
        contact: Contact,
        jobs: Sequence[AlertJob],
        more_count: int,
    ) -> PreparedMessage:
        """The message for one Candidate's Job_Alert, in their language (3.2)."""
        if not jobs:
            raise ValueError("a Job_Alert lists at least one job (2.3)")
        language = resolve_language(contact.locale)
        token = sign_stop_token(
            account_identifier, secret=self._secret, now=self._clock(), ttl_days=self._ttl_days
        )
        key = alert_key(account_identifier, business_date)
        return PreparedMessage(
            recipient_email=contact.email,
            template_id=TEMPLATE_ID,
            data={
                **render_jobs(jobs, more_count, language, self._base),
                "matches_url": self._base + MATCHES_PATH,
                "stop_url": f"{self._base}{STOP_PATH}?token={quote(token, safe='')}",
                "settings_url": self._base + SETTINGS_PATH,
            },
            locale=language,
            idempotency_key=key,
            correlation_ref=key,
        )

    async def send(
        self,
        *,
        account_identifier: str,
        business_date: date,
        contact: Contact,
        jobs: Sequence[AlertJob],
        more_count: int,
    ) -> bool:
        """True when the email was accepted for delivery; False when it failed (5.2)."""
        prepared = self.prepare(
            account_identifier=account_identifier,
            business_date=business_date,
            contact=contact,
            jobs=jobs,
            more_count=more_count,
        )
        try:
            state = await self._engine.submit(prepared)
        except EmailCapabilityError as exc:
            logger.warning(
                "job alert for account %s not sent: %s", account_identifier, type(exc).__name__
            )
            return False
        if state.status in (DeliveryStatus.ACCEPTED, DeliveryStatus.SENT):
            return True
        logger.warning(
            "job alert for account %s ended as %s", account_identifier, state.status.value
        )
        return False
