"""Recording fakes for the Assistant's sources and services (tasks 2.4, 2.5)."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from app.clients.assistant_sources import SourceRefused, SourceUnavailable
from app.models.matching_enums import Band
from app.schemas.assistant_context import (
    AdminApplication,
    AdminApplicationPage,
    AdminJob,
    ApplicationCandidate,
    ApplicationJob,
    CandidateFileForAssistant,
    CandidateListItem,
    CandidatePage,
    CandidateSelf,
    CvSelf,
    CvVersionStatus,
    FileCv,
    FileRecord,
    FileTimelineEntry,
    MeetingAdmin,
    MeetingFormat,
    OpenJob,
    OwnApplication,
    ReferralCount,
    ReferrerAwaiting,
    ReferrerJob,
    ReferrerSelf,
    SchedulingSelf,
    ThreadSummary,
)
from app.services.assistant.context import ContextBuilder
from app.services.guidance import CvGuidanceView
from app.services.matching import JobSummary, MatchAdminView, MatchSelfView, NotConfirmed
from app.services.session import Role, Session

NOW = datetime(2026, 11, 26, 8, 0, tzinfo=UTC)
CANDIDATE = Session(account_identifier="acc-candidate", role=Role.CANDIDATE)
REFERRER = Session(account_identifier="acc-referrer", role=Role.REFERRER)
ADMIN = Session(account_identifier="acc-admin", role=Role.HL_ADMIN)
RECORD = uuid.UUID("11111111-1111-1111-1111-111111111111")
JOB = uuid.UUID("22222222-2222-2222-2222-222222222222")
JOB_SUMMARY = JobSummary(
    job_id=str(JOB),
    title="Backend Engineer",
    company_name="Example Cloud Ltd",
    location="Haifa",
    remote=None,
    status="Open",
)


class Calls:
    def __init__(self) -> None:
        self.log: list[tuple[str, str]] = []

    def note(self, name: str, token: str) -> None:
        self.log.append((name, token))


class FakeCandidates:
    def __init__(self, calls: Calls, *, fail: bool = False) -> None:
        self.calls, self.fail = calls, fail

    def _hit(self, name: str, token: str) -> None:
        self.calls.note(name, token)
        if self.fail:
            raise SourceUnavailable("down")

    async def me(self, token: str) -> CandidateSelf | None:
        self._hit("me", token)
        return CandidateSelf(
            id=RECORD,
            lifecycle_state="Under_Review",
            full_name="Lina (invented)",
            location="Haifa",
            years_experience=3,
            desired_title="Backend Engineer",
            key_skills=["Python"],
            preferred_languages=["Arabic"],
            updated_at=NOW,
        )

    async def my_cv(self, token: str) -> CvSelf | None:
        self._hit("my_cv", token)
        return CvSelf(
            current_facts={"skill_1": "Python"},
            versions=[
                CvVersionStatus(
                    parse_status="Confirmed", uploaded_at=NOW, is_current=True, confirmed_at=NOW
                )
            ],
        )

    async def my_scheduling(self, token: str) -> SchedulingSelf | None:
        self._hit("my_scheduling", token)
        return None

    async def my_threads(self, token: str) -> list[ThreadSummary]:
        self._hit("my_threads", token)
        return [
            ThreadSummary(
                id=uuid.uuid4(), subject="About my CV", last_message_at=NOW, message_count=2
            )
        ]

    async def admin_candidates(
        self,
        token: str,
        *,
        state: str | None = None,
        name_contains: str | None = None,
        limit: int = 25,
    ) -> CandidatePage:
        self._hit(f"admin_candidates:{state}:{name_contains}", token)
        items = [
            CandidateListItem(
                id=RECORD,
                lifecycle_state="Registered",
                full_name="Lina Haddad (invented)",
                location="Haifa",
                years_experience=3,
                desired_title=None,
                created_at=NOW,
                updated_at=NOW,
            )
        ]
        if name_contains == "nobody":
            items = []
        return CandidatePage(items=items, total=len(items))

    async def admin_review_queue(self, token: str) -> list[CandidateListItem]:
        self._hit("admin_review_queue", token)
        return []

    async def admin_meetings_on(
        self, token: str, *, day: date, utc_offset_minutes: int
    ) -> list[MeetingAdmin]:
        self._hit(f"admin_meetings_on:{day}:{utc_offset_minutes}", token)
        return [
            MeetingAdmin(
                id=uuid.uuid4(),
                record_id=RECORD,
                status="Confirmed",
                start=NOW,
                duration_minutes=30,
                format=MeetingFormat(kind="video"),
            )
        ]

    async def admin_pending_outcomes(self, token: str) -> list[MeetingAdmin]:
        self._hit("admin_pending_outcomes", token)
        return []

    async def admin_file(
        self, token: str, record_id: uuid.UUID
    ) -> CandidateFileForAssistant | None:
        self._hit(f"admin_file:{record_id}", token)
        return CandidateFileForAssistant(
            record=FileRecord(
                id=RECORD,
                lifecycle_state="Approved_Active",
                full_name="Lina Haddad (invented)",
                location="Haifa",
                years_experience=3,
                desired_title="Backend Engineer",
                key_skills=["Python"],
                preferred_languages=None,
                created_at=NOW,
                updated_at=NOW,
            ),
            cv=FileCv(current_facts={"skill_1": "Python"}),
            timeline=[
                FileTimelineEntry(
                    event_type="lifecycle_transition", to_state="Approved_Active", created_at=NOW
                )
            ],
        )


class FakeJobs:
    def __init__(self, calls: Calls) -> None:
        self.calls = calls

    def _open(self, title: str, job_id: uuid.UUID = JOB) -> OpenJob:
        return OpenJob(
            id=job_id,
            title=title,
            company_name="Example Cloud Ltd",
            location="Haifa",
            is_remote=False,
            employment_type="full_time",
            seniority="mid",
            required_skills=["Python"],
            nice_to_have_skills=[],
            expiry_date=date(2027, 1, 25),
            referral_available=True,
        )

    async def open_jobs(self, token: str, *, query: str | None = None) -> list[OpenJob]:
        self.calls.note(f"open_jobs:{query}", token)
        jobs = [
            self._open("Backend Engineer"),
            self._open("Backend Engineer (Python)", uuid.uuid4()),
        ]
        return [j for j in jobs if not query or query.casefold() in j.title.casefold()]

    async def referrer_jobs(self, token: str) -> list[ReferrerJob]:
        self.calls.note("referrer_jobs", token)
        return [
            ReferrerJob(
                id=JOB,
                title="Platform Engineer",
                company_name="Example Cloud Ltd",
                status="Open",
                is_open=True,
                expiry_date=date(2027, 1, 25),
                referral_count=ReferralCount(available=True, count=1),
            )
        ]

    async def referrer_threads(self, token: str) -> list[ThreadSummary]:
        self.calls.note("referrer_threads", token)
        return []

    async def admin_jobs(
        self, token: str, *, status: str | None = None, query: str | None = None
    ) -> list[AdminJob]:
        self.calls.note(f"admin_jobs:{query}", token)
        return [
            AdminJob(
                id=JOB,
                title="Backend Engineer",
                company_name="Example Cloud Ltd",
                source="hl",
                status="Open",
                is_open=True,
                expiry_date=date(2027, 1, 25),
                created_at=NOW,
            )
        ]


class FakeApplications:
    def __init__(self, calls: Calls) -> None:
        self.calls = calls

    async def own_applications(self, token: str) -> list[OwnApplication]:
        self.calls.note("own_applications", token)
        return [
            OwnApplication(
                id=uuid.uuid4(),
                job_id=JOB,
                status="Submitted",
                status_changed_at=NOW,
                job=ApplicationJob(
                    title="Backend Engineer", company_name="Example Cloud Ltd", is_open=True
                ),
            )
        ]

    async def admin_applications(
        self, token: str, *, needs_attention: bool | None = None, job_id: uuid.UUID | None = None
    ) -> AdminApplicationPage:
        self.calls.note(f"admin_applications:{needs_attention}", token)
        return AdminApplicationPage(
            items=[
                AdminApplication(
                    id=uuid.uuid4(),
                    job_id=JOB,
                    status="Submitted",
                    needs_attention=True,
                    status_changed_at=NOW,
                    job=None,
                    candidate=ApplicationCandidate(
                        record_id=RECORD,
                        full_name="Lina (invented)",
                        lifecycle_state="Approved_Active",
                    ),
                )
            ],
            active_count=4,
        )


class FakeIdentity:
    def __init__(self, calls: Calls, *, refuse: bool = False) -> None:
        self.calls, self.refuse = calls, refuse

    async def my_referrer_profile(self, token: str) -> ReferrerSelf | None:
        self.calls.note("my_referrer_profile", token)
        if self.refuse:
            raise SourceRefused("no")
        return ReferrerSelf(
            full_name="Rami (invented)",
            company_name="Example Cloud Ltd",
            job_title="Senior",
            approval_state="Approved",
            updated_at=NOW,
        )

    async def referrers_awaiting(self, token: str) -> list[ReferrerAwaiting]:
        self.calls.note("referrers_awaiting", token)
        return [
            ReferrerAwaiting(
                account_id=uuid.uuid4(),
                full_name="Tamar (invented)",
                company_name="Sample Systems",
                job_title="Manager",
                approval_state="Pending_Approval",
                created_at=NOW,
            )
        ]


class FakeMatches:
    def __init__(self, calls: Calls, *, confirmed: bool = True) -> None:
        self.calls, self.confirmed = calls, confirmed

    def _view(self) -> MatchSelfView:
        return MatchSelfView(
            job=JOB_SUMMARY,
            score=61,
            band=Band.POSSIBLE_FIT,
            explanation={"reason": "Matches Python."},
            stale=False,
            computed_at=NOW,
        )

    async def list_self(
        self, *, session: Session, language: Any = "en"
    ) -> list[MatchSelfView] | NotConfirmed:
        self.calls.note("list_self", session.account_identifier)
        return [self._view()] if self.confirmed else NotConfirmed()

    async def get_self(
        self, *, session: Session, job_id: str, language: Any = "en"
    ) -> MatchSelfView | NotConfirmed:
        self.calls.note(f"get_self:{job_id}", session.account_identifier)
        return self._view() if self.confirmed else NotConfirmed()

    async def ranking(
        self, *, session: Session, job_id: str, band: Any = None, language: Any = "en"
    ) -> list[MatchAdminView]:
        self.calls.note(f"ranking:{job_id}", session.account_identifier)
        return [
            MatchAdminView(
                record_id=str(RECORD),
                full_name="Lina (invented)",
                lifecycle_state="Approved_Active",
                score=95,
                band=Band.RECOMMENDED,
                explanation={},
                stale=False,
                computed_at=NOW,
            )
        ]

    async def candidate_matches(
        self, *, session: Session, record_id: str, language: Any = "en"
    ) -> list[MatchAdminView]:
        self.calls.note(f"candidate_matches:{record_id}", session.account_identifier)
        return []


class FakeGuidance:
    def __init__(self, calls: Calls) -> None:
        self.calls = calls

    async def get_self(
        self, *, session: Session, job_id: str | None, language: Any = "en"
    ) -> CvGuidanceView | NotConfirmed:
        self.calls.note(f"guidance:{job_id}", session.account_identifier)
        return CvGuidanceView(
            job=None,
            items=[
                {"title": "Say where you used Python", "why": "It is only in your skills list."}
            ],
            stale=False,
        )


def make_builder(calls: Calls, **overrides: Any) -> ContextBuilder:
    parts: dict[str, Any] = {
        "candidates": FakeCandidates(calls),
        "jobs": FakeJobs(calls),
        "applications": FakeApplications(calls),
        "identity": FakeIdentity(calls),
        "matches": FakeMatches(calls),
        "guidance": FakeGuidance(calls),
    }
    parts.update(overrides)
    return ContextBuilder(clock=lambda: NOW, **parts)
