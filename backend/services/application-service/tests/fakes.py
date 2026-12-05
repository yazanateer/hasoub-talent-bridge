"""Test doubles for the three peer contracts, the clock, the queue and the email sender.

No test needs a running peer service, AWS or real email.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from shared.email.interface import OutcomeKind, SendOutcome
from shared.email.messages import RenderedMessage

from app.clients.candidate import (
    APPROVED_ACTIVE,
    CandidateSummary,
    CandidateUnavailableError,
    LifecycleOutcome,
    LifecycleState,
    NoRecord,
    Placed,
    PlacementOutcome,
    PlacementRequest,
    SummaryOutcome,
    Unavailable,
)
from app.clients.identity import ContactNotFoundError, Recipient
from app.clients.job import JobSnapshot, JobUnavailableError
from app.services.notifications import NudgeOutcome
from app.services.session import Role, Session
from app.worker.queue import WorkItem

START = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


class SettableClock:
    def __init__(self, now: datetime = START) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> datetime:
        self.now += timedelta(**delta)
        return self.now


class FakeJobClient:
    def __init__(self) -> None:
        self.jobs: dict[uuid.UUID, JobSnapshot] = {}
        self.unavailable = False
        self.get_job_calls: list[uuid.UUID] = []
        self.batch_calls: list[list[uuid.UUID]] = []

    def add(
        self,
        *,
        is_open: bool = True,
        title: str = "Backend Engineer",
        company_name: str = "Acme",
        job_id: uuid.UUID | None = None,
        source: str = "HL_Posted",
        posted_by: uuid.UUID | None = None,
    ) -> JobSnapshot:
        job = JobSnapshot(
            id=job_id or uuid.uuid4(),
            title=title,
            company_name=company_name,
            is_open=is_open,
            application_link=f"https://careers.example/{uuid.uuid4().hex[:8]}?ref=hl",
            source=source,
            posted_by=posted_by or uuid.uuid4(),
        )
        self.jobs[job.id] = job
        return job

    def add_referral(
        self,
        *,
        is_open: bool = True,
        posted_by: uuid.UUID | None = None,
        title: str = "Backend Engineer",
        company_name: str = "Acme",
    ) -> JobSnapshot:
        """A Referral_Job posted by ``posted_by`` (a fresh Referrer id by default)."""
        return self.add(
            is_open=is_open,
            source="Referral",
            posted_by=posted_by,
            title=title,
            company_name=company_name,
        )

    def set_open(self, job_id: uuid.UUID, is_open: bool) -> None:
        self.jobs[job_id] = replace(self.jobs[job_id], is_open=is_open)

    def set_source(self, job_id: uuid.UUID, source: str) -> None:
        self.jobs[job_id] = replace(self.jobs[job_id], source=source)

    async def get_job(self, job_id: uuid.UUID) -> JobSnapshot | None:
        self.get_job_calls.append(job_id)
        if self.unavailable:
            raise JobUnavailableError("job-service request failed")
        return self.jobs.get(job_id)

    async def get_jobs(self, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, JobSnapshot]:
        self.batch_calls.append(list(ids))
        if self.unavailable:
            raise JobUnavailableError("job-service request failed")
        return {i: self.jobs[i] for i in ids if i in self.jobs}


class FakeCandidateClient:
    def __init__(self) -> None:
        self.lifecycle: LifecycleOutcome = LifecycleState(APPROVED_ACTIVE)
        self.lifecycle_calls: list[str] = []
        self.summaries: dict[uuid.UUID, CandidateSummary] = {}
        self.lookup_unavailable = False
        self.lookup_calls: list[list[uuid.UUID]] = []
        self.summary_calls: list[uuid.UUID] = []
        self.placement_outcome: PlacementOutcome = Placed()
        self.placement_calls: list[PlacementRequest] = []

    def add_summary(self, account_id: uuid.UUID, full_name: str = "Dana Haddad") -> None:
        self.summaries[account_id] = CandidateSummary(
            account_identifier=account_id,
            record_id=uuid.uuid4(),
            full_name=full_name,
            lifecycle_state=APPROVED_ACTIVE,
        )

    async def get_own_lifecycle(self, credentials: str) -> LifecycleOutcome:
        self.lifecycle_calls.append(credentials)
        return self.lifecycle

    async def lookup_candidates(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, CandidateSummary]:
        self.lookup_calls.append(list(account_ids))
        if self.lookup_unavailable:
            raise CandidateUnavailableError("candidate-service request failed")
        return {i: self.summaries[i] for i in account_ids if i in self.summaries}

    async def get_candidate_summary(self, account_id: uuid.UUID) -> SummaryOutcome:
        self.summary_calls.append(account_id)
        if self.lookup_unavailable:
            return Unavailable()
        summary = self.summaries.get(account_id)
        return NoRecord() if summary is None else summary

    async def request_placement(self, req: PlacementRequest) -> PlacementOutcome:
        self.placement_calls.append(req)
        return self.placement_outcome


class FakeIdentityClient:
    """Sessions keyed by bearer token; an Exception value is raised instead."""

    def __init__(self) -> None:
        self.sessions: dict[str, Session | Exception] = {}
        self.contacts: dict[uuid.UUID, Recipient] = {}
        self.contact_error: Exception | None = None
        self.contact_calls: list[uuid.UUID] = []
        self.hl_recipients: list[Recipient] = []
        self.hl_recipients_error: Exception | None = None
        self.hl_recipients_calls = 0

    def sign_in(self, role: Role, account_id: uuid.UUID | None = None) -> tuple[str, Session]:
        session = Session(account_id=account_id or uuid.uuid4(), role=role)
        token = f"token-{uuid.uuid4().hex}"
        self.sessions[token] = session
        return token, session

    async def resolve_session(self, credentials: str) -> Session:
        from app.clients.identity import IdentityUnauthenticatedError

        found = self.sessions.get(credentials)
        if found is None:
            raise IdentityUnauthenticatedError("identity-service rejected the credentials")
        if isinstance(found, Exception):
            raise found
        return found

    async def get_contact(self, account_id: uuid.UUID) -> Recipient:
        self.contact_calls.append(account_id)
        if self.contact_error is not None:
            raise self.contact_error
        contact = self.contacts.get(account_id)
        if contact is None:
            raise ContactNotFoundError("identity-service has no such active account")
        return contact

    async def get_hl_recipients(self) -> list[Recipient]:
        self.hl_recipients_calls += 1
        if self.hl_recipients_error is not None:
            raise self.hl_recipients_error
        return list(self.hl_recipients)


class RecordingQueue:
    """Collects enqueued items without running them."""

    def __init__(self) -> None:
        self.items: list[WorkItem] = []

    async def enqueue(self, item: WorkItem) -> None:
        self.items.append(item)


class CapturingSender:
    """An EmailSender that records each rendered message instead of sending it."""

    name = "capturing"

    def __init__(self) -> None:
        self.messages: list[RenderedMessage] = []
        self.outcome = OutcomeKind.SENT

    async def send(self, message: RenderedMessage) -> SendOutcome:
        if self.outcome is OutcomeKind.SENT:
            self.messages.append(message)
        return SendOutcome(self.outcome)


@dataclass
class RecordingNotifier:
    """A NudgeNotifier that records each call; ``fail`` makes it report a failure."""

    fail: bool = False
    raises: bool = False
    calls: list[dict[str, object]] = field(default_factory=list)

    async def send_nudge(
        self,
        *,
        application_id: uuid.UUID,
        cycle: int,
        recipient: Recipient,
        job_title: str,
        company_name: str,
    ) -> NudgeOutcome:
        self.calls.append(
            {
                "application_id": application_id,
                "cycle": cycle,
                "recipient": recipient,
                "job_title": job_title,
                "company_name": company_name,
            }
        )
        if self.raises:
            raise RuntimeError("smtp exploded for someone@example.com")
        return NudgeOutcome(sent=not self.fail)


def candidate(account_id: uuid.UUID | None = None) -> Session:
    return Session(account_id=account_id or uuid.uuid4(), role=Role.CANDIDATE)


def admin(account_id: uuid.UUID | None = None) -> Session:
    return Session(account_id=account_id or uuid.uuid4(), role=Role.HL_ADMIN)


def referrer(account_id: uuid.UUID | None = None) -> Session:
    return Session(account_id=account_id or uuid.uuid4(), role=Role.REFERRER)
