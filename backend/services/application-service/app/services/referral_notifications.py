"""Referral-request emails through the shared Email_Capability (referral-requests 9).

Three events, each sent only after the creation or transition has committed:

- created: one email to each Active HL_Admin, linking to the HL queue (9.1);
- forwarded: one email to the Owning_Referrer, linking to their request page (9.2);
- answered (Referred or Declined): one email to the Candidate with the Job's title
  and company, linking to their request page (9.3); without them when the Job
  contract is unavailable (9.12).

Every email is keyed ``referral-request:{id}:{to_status}:{recipient}``, so a repeated
or retried delivery never sends a second message (9.5). Content carries no
Candidate name or address, no referral link and no Referrer identity, and the
Declined text is the same whichever Role declined (9.6). Recipients' addresses are
held in memory only and never logged (9.8, NFR 2.2). Nothing here raises: a failed
or unresolved delivery is recorded by the engine and the caller's result is
unchanged (9.10, 9.11).
"""

import logging
import uuid
from typing import Protocol

from shared.email.engine import DeliveryEngine
from shared.email.errors import EmailCapabilityError
from shared.email.messages import PreparedMessage
from shared.email.store import DeliveryStatus

from app.clients.identity import (
    ContactNotFoundError,
    IdentityClient,
    IdentityUnavailableError,
    Recipient,
)
from app.clients.job import JobClient, JobUnavailableError
from app.models.enums import ReferralStatus

logger = logging.getLogger(__name__)

CREATED_TEMPLATE = "referral_request_created"
FORWARDED_TEMPLATE = "referral_request_forwarded"
OUTCOME_TEMPLATES: dict[ReferralStatus, tuple[str, str]] = {
    # (with the Job's title and company, without them)
    ReferralStatus.REFERRED: ("referral_request_referred", "referral_request_referred_no_job"),
    ReferralStatus.DECLINED: ("referral_request_declined", "referral_request_declined_no_job"),
}
ADMIN_QUEUE_PATH = "/admin/referral-requests"
REFERRER_REQUEST_PATH = "/referrer/referral-requests/{id}"
CANDIDATE_REQUEST_PATH = "/candidate/referral-requests/{id}"
# The recipient part of the key when the HL recipient set could not be resolved.
HL_RECIPIENTS = "hl"


def referral_email_key(request_id: uuid.UUID, to_status: ReferralStatus, recipient: str) -> str:
    """One email per recipient per transition (9.5)."""
    return f"referral-request:{request_id}:{to_status.value}:{recipient}"


class ReferralNotifier(Protocol):
    async def request_created(self, request_id: uuid.UUID) -> None: ...

    async def request_forwarded(
        self, request_id: uuid.UUID, owning_referrer_account_id: uuid.UUID
    ) -> None: ...

    async def request_answered(
        self,
        request_id: uuid.UUID,
        outcome: ReferralStatus,
        candidate_account_id: uuid.UUID,
        job_id: uuid.UUID,
    ) -> None: ...


class EmailReferralNotifier:
    def __init__(
        self,
        engine: DeliveryEngine,
        identity: IdentityClient,
        jobs: JobClient,
        *,
        link_base_url: str,
    ) -> None:
        self._engine = engine
        self._identity = identity
        self._jobs = jobs
        self._base = link_base_url.rstrip("/")

    async def request_created(self, request_id: uuid.UUID) -> None:
        status = ReferralStatus.REQUESTED
        try:
            recipients = await self._identity.get_hl_recipients()
        except IdentityUnavailableError:
            await self._unresolved(request_id, status, HL_RECIPIENTS, CREATED_TEMPLATE)
            return
        if not recipients:
            await self._unresolved(request_id, status, HL_RECIPIENTS, CREATED_TEMPLATE)
            return
        data = {"queue_url": f"{self._base}{ADMIN_QUEUE_PATH}"}
        for recipient in recipients:
            ref = str(recipient.account_id) if recipient.account_id else HL_RECIPIENTS
            await self._send(request_id, status, ref, CREATED_TEMPLATE, recipient, data)

    async def request_forwarded(
        self, request_id: uuid.UUID, owning_referrer_account_id: uuid.UUID
    ) -> None:
        data = {"request_url": f"{self._base}{REFERRER_REQUEST_PATH.format(id=request_id)}"}
        await self._send_to_account(
            request_id,
            ReferralStatus.SENT_TO_REFERRER,
            owning_referrer_account_id,
            FORWARDED_TEMPLATE,
            data,
        )

    async def request_answered(
        self,
        request_id: uuid.UUID,
        outcome: ReferralStatus,
        candidate_account_id: uuid.UUID,
        job_id: uuid.UUID,
    ) -> None:
        with_job, without_job = OUTCOME_TEMPLATES[outcome]
        data = {"request_url": f"{self._base}{CANDIDATE_REQUEST_PATH.format(id=request_id)}"}
        template = without_job
        try:
            job = await self._jobs.get_job(job_id)
        except JobUnavailableError:
            job = None
        if job is not None:
            template = with_job
            data = {**data, "job_title": job.title, "company_name": job.company_name}
        await self._send_to_account(request_id, outcome, candidate_account_id, template, data)

    async def _send_to_account(
        self,
        request_id: uuid.UUID,
        status: ReferralStatus,
        account_id: uuid.UUID,
        template: str,
        data: dict[str, str],
    ) -> None:
        ref = str(account_id)
        try:
            recipient = await self._identity.get_contact(account_id)
        except (ContactNotFoundError, IdentityUnavailableError):
            await self._unresolved(request_id, status, ref, template)
            return
        await self._send(request_id, status, ref, template, recipient, data)

    async def _send(
        self,
        request_id: uuid.UUID,
        status: ReferralStatus,
        recipient_ref: str,
        template: str,
        recipient: Recipient,
        data: dict[str, str],
    ) -> None:
        key = referral_email_key(request_id, status, recipient_ref)
        prepared = PreparedMessage(
            recipient_email=recipient.email or None,
            template_id=template,
            data=data,
            locale=recipient.locale,
            idempotency_key=key,
            correlation_ref=key,
        )
        try:
            state = await self._engine.submit(prepared)
        except EmailCapabilityError as exc:
            # A missing address is recorded as Failed by the engine before it raises.
            logger.warning(
                "referral email %s for request %s not sent: %s",
                template,
                request_id,
                type(exc).__name__,
            )
            return
        except Exception:
            logger.exception("referral email %s for request %s failed", template, request_id)
            return
        if state.status is DeliveryStatus.FAILED:
            logger.warning(
                "referral email %s for request %s ended as %s",
                template,
                request_id,
                state.status.value,
            )

    async def _unresolved(
        self, request_id: uuid.UUID, status: ReferralStatus, recipient_ref: str, template: str
    ) -> None:
        """Record a delivery whose recipient could not be resolved (9.10, 9.11).

        The engine stores it as ``Failed`` (recipient unresolved) under the same key,
        so the failure is kept with the email capability's other delivery records.
        """
        await self._send(
            request_id, status, recipient_ref, template, Recipient(email="", locale=None), {}
        )
