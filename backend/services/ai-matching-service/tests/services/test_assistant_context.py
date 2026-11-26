"""ContextBuilder (ai-help-assistant task 2.4), with fake sources and services.

The fakes record every call, so these tests show which reads a Topic makes, with
which token, and what Facts come back. Per-Role scope across the whole catalog is
tested in task 2.5.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any

import pytest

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
from app.services.assistant.context import ContextBuilder, ContextPack, Fact
from app.services.assistant.topics import Entity, Topic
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


def _builder(calls: Calls, **overrides: Any) -> ContextBuilder:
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


def _values(pack: ContextPack, label: str) -> list[str]:
    return [fact.value for fact in pack.facts if fact.label == label]


async def test_next_step_points_to_the_page_for_the_state() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=CANDIDATE, token="cand-token", topics=[Topic.MY_NEXT_STEP], language="en"
    )

    (next_step,) = [f for f in pack.facts if f.label == "candidate.next_step"]
    assert (next_step.value, next_step.route) == ("Under_Review", "/candidate/cv")
    assert calls.log == [("me", "cand-token")]


async def test_every_fact_has_an_id_topic_and_route() -> None:
    pack = await _builder(Calls()).build(
        session=CANDIDATE,
        token="t",
        topics=[Topic.MY_PROFILE, Topic.MY_CV, Topic.MY_APPLICATIONS],
        language="en",
    )

    assert pack.facts
    assert all(
        isinstance(f, Fact) and f.id.startswith(f.topic.value) and f.route for f in pack.facts
    )
    assert len({f.id for f in pack.facts}) == len(pack.facts)


async def test_matches_and_guidance_come_from_this_services_own_layer() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=CANDIDATE, token="t", topics=[Topic.MY_MATCHES, Topic.MY_GUIDANCE], language="en"
    )

    assert _values(pack, "match.band") == ["Possible_Fit"]
    assert _values(pack, "match.score") == ["61"]
    assert _values(pack, "guidance.tip") == ["Say where you used Python"]
    assert ("list_self", "acc-candidate") in calls.log
    assert str(JOB) in pack.job_ids


async def test_a_match_for_a_named_job_resolves_against_open_jobs() -> None:
    calls = Calls()
    await _builder(calls).build(
        session=CANDIDATE,
        token="t",
        topics=[Topic.MY_MATCHES],
        mentions={Entity.JOB: "backend engineer"},
        language="en",
    )

    assert ("open_jobs:backend engineer", "t") in calls.log
    assert (f"get_self:{JOB}", "acc-candidate") in calls.log


async def test_an_ambiguous_job_mention_resolves_to_nothing() -> None:
    calls = Calls()
    builder = _builder(calls)
    assert await builder.resolve_job(session=CANDIDATE, token="t", mention="backend") is None
    assert (
        await builder.resolve_job(session=REFERRER, token="t", mention="Backend Engineer") is None
    )


async def test_unconfirmed_cv_says_so_and_links_to_the_cv_page() -> None:
    pack = await _builder(Calls(), matches=FakeMatches(Calls(), confirmed=False)).build(
        session=CANDIDATE, token="t", topics=[Topic.MY_MATCHES], language="en"
    )
    (fact,) = pack.facts
    assert (fact.label, fact.route) == ("match.cv_not_confirmed", "/candidate/cv")


async def test_referrer_counts_never_name_a_candidate() -> None:
    pack = await _builder(Calls()).build(
        session=REFERRER,
        token="ref-token",
        topics=[Topic.MY_REFERRAL_COUNTS, Topic.MY_REFERRER_STATUS],
        language="en",
    )

    assert _values(pack, "job.referred_count") == ["1"]
    assert _values(pack, "referrer.state") == ["Approved"]
    assert pack.record_ids == ()


async def test_admin_queues_count_each_queue() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=ADMIN, token="admin-token", topics=[Topic.QUEUES], language="en"
    )

    assert _values(pack, "queue.new_registrations") == ["1"]
    assert _values(pack, "queue.referrers_pending") == ["1"]
    assert {token for _, token in calls.log} == {"admin-token"}


async def test_meetings_today_use_the_jerusalem_day_and_offset() -> None:
    calls = Calls()
    await _builder(calls).build(session=ADMIN, token="a", topics=[Topic.MEETINGS], language="en")

    assert ("admin_meetings_on:2026-11-26:120", "a") in calls.log


async def test_candidate_summary_reads_the_file_for_one_named_candidate() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=ADMIN,
        token="a",
        topics=[Topic.CANDIDATE_SUMMARY],
        mentions={Entity.CANDIDATE: "Lina"},
        language="en",
    )

    assert (f"admin_file:{RECORD}", "a") in calls.log
    assert _values(pack, "candidate.state") == ["Approved_Active"]
    assert pack.record_ids == (str(RECORD),)


async def test_an_unknown_candidate_reads_no_file() -> None:
    calls = Calls()
    pack = await _builder(calls).build(
        session=ADMIN,
        token="a",
        topics=[Topic.CANDIDATE_SUMMARY],
        mentions={Entity.CANDIDATE: "nobody"},
        language="en",
    )

    assert not any(name.startswith("admin_file") for name, _ in calls.log)
    assert _values(pack, "candidate.not_found") == ["true"]


async def test_job_ranking_names_band_and_score() -> None:
    pack = await _builder(Calls()).build(
        session=ADMIN,
        token="a",
        topics=[Topic.JOB_RANKING],
        mentions={Entity.JOB: "Backend Engineer"},
        language="en",
    )

    assert _values(pack, "ranking.band") == ["Recommended"]
    assert _values(pack, "ranking.score") == ["95"]
    assert all(
        f.route == f"/admin/jobs/{JOB}/ranking"
        for f in pack.facts
        if f.label.startswith("ranking.")
    )


async def test_a_failed_source_marks_its_topic_and_the_rest_still_answers() -> None:
    calls = Calls()
    pack = await _builder(calls, candidates=FakeCandidates(calls, fail=True)).build(
        session=CANDIDATE, token="t", topics=[Topic.MY_STATUS, Topic.MY_APPLICATIONS], language="en"
    )

    assert pack.unavailable == (Topic.MY_STATUS,)
    assert _values(pack, "application.status") == ["Submitted"]


async def test_a_refused_source_adds_nothing_and_no_marker() -> None:
    calls = Calls()
    pack = await _builder(calls, identity=FakeIdentity(calls, refuse=True)).build(
        session=REFERRER, token="t", topics=[Topic.MY_REFERRER_STATUS], language="en"
    )

    assert pack.facts == ()
    assert pack.unavailable == ()


@pytest.mark.parametrize("topic", [Topic.HOW_IT_WORKS])
async def test_help_only_topics_read_nothing(topic: Topic) -> None:
    calls = Calls()
    pack = await _builder(calls).build(session=CANDIDATE, token="t", topics=[topic], language="en")

    assert pack.facts == ()
    assert calls.log == []
