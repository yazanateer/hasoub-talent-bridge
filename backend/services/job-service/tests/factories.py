"""Builders and fakes for the threads tests (job-service)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.identity import (
    AccountNotFoundError,
    Contact,
    HlRecipient,
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    ReferrerNotFoundError,
    UnrecognizedRoleError,
)
from app.models.enums import EmploymentType, JobReason, JobSource, JobStatus, Seniority
from app.models.job import Job
from app.services.session import ApprovalState, ReferrerStanding, Role, Session

NOW = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)

ADMIN = Session(account_id=uuid.UUID(int=1), role=Role.HL_ADMIN)
OTHER_ADMIN = Session(account_id=uuid.UUID(int=2), role=Role.HL_ADMIN)
CANDIDATE = Session(account_id=uuid.UUID(int=3), role=Role.CANDIDATE)


def referrer(n: int = 10) -> Session:
    return Session(account_id=uuid.UUID(int=n), role=Role.REFERRER)


@dataclass
class FixedClock:
    now: datetime = NOW

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now = self.now + delta


@dataclass
class FakeIdentity:
    """Answers the standing, HL recipients and contact contracts from memory."""

    standings: dict[uuid.UUID, ApprovalState | None] = field(default_factory=dict)
    admins: list[HlRecipient] = field(default_factory=list)
    contacts: dict[uuid.UUID, Contact] = field(default_factory=dict)
    available: bool = True
    calls: list[str] = field(default_factory=list)
    # Bearer token -> Session; the token "weird" has an unrecognized Role.
    sessions: dict[str, Session] = field(default_factory=dict)

    def _check(self) -> None:
        if not self.available:
            raise IdentityUnavailableError("identity-service request failed")

    async def resolve_session(self, credentials: str) -> Session:
        self._check()
        if credentials == "weird":
            raise UnrecognizedRoleError("unknown role")
        if credentials not in self.sessions:
            raise IdentityUnauthenticatedError("rejected")
        return self.sessions[credentials]

    async def get_standing(self, account_id: uuid.UUID) -> ReferrerStanding:
        self.calls.append(f"standing:{account_id}")
        self._check()
        if account_id not in self.standings:
            raise ReferrerNotFoundError("no such referrer")
        return ReferrerStanding(
            account_id=account_id,
            approval_state=self.standings[account_id],
            full_name=None,
            company_name=None,
        )

    async def get_standings(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, ReferrerStanding]:
        return {a: await self.get_standing(a) for a in account_ids if a in self.standings}

    async def list_hl_recipients(self) -> list[HlRecipient]:
        self.calls.append("hl_recipients")
        self._check()
        return list(self.admins)

    async def get_contact(self, account_id: uuid.UUID) -> Contact:
        self.calls.append(f"contact:{account_id}")
        self._check()
        if account_id not in self.contacts:
            raise AccountNotFoundError("no such account")
        return self.contacts[account_id]


async def make_job(
    db: AsyncSession,
    *,
    posted_by: uuid.UUID,
    source: JobSource = JobSource.REFERRAL,
    status: JobStatus = JobStatus.OPEN,
) -> Job:
    closed = status is JobStatus.CLOSED
    job = Job(
        id=uuid.uuid4(),
        title="Backend Engineer",
        company_name="Acme",
        location="Haifa",
        is_remote=False,
        employment_type=EmploymentType.FULL_TIME,
        seniority=Seniority.MID,
        description="Build things.",
        application_link="https://acme.example/jobs/1",
        source=source,
        posted_by=posted_by,
        expiry_date=date(2027, 1, 1),
        status=status,
        revision=1,
        closed_reason=JobReason.CLOSED if closed else None,
        closed_at=NOW if closed else None,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(job)
    await db.commit()
    return job
