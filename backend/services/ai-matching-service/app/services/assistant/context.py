"""ContextBuilder: from the chosen Topics to the Facts an Answer may use.

For each Topic the builder calls its source as the Asker (their own token) or,
for scores and guidance, this service's own MatchService and GuidanceService
with the Asker's Session; never another service's database (design, "Sources").
Each projection becomes short Facts: an id, the Topic, a stable label, a value
copied from the data, and the Frontend page where the Asker can see it (3.4).
Values are never model text.

A job or candidate mention is resolved only against a list the Asker can already
read; anything ambiguous or unknown yields no entity (2.8). A source that fails
yields no Facts and marks its Topic unavailable, so the Answer can say that part
is missing while the rest still answers (8.2). A refusal (401/403), or a
job or record this service's MatchService does not know, yields no Facts and no
marker: the Role catalog already keeps such Topics out.
"""

import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from app.clients.assistant_sources import SourceRefused, SourceUnavailable
from app.schemas.assistant_context import (
    AdminApplicationPage,
    AdminJob,
    CandidateFileForAssistant,
    CandidateListItem,
    CandidatePage,
    CandidateSelf,
    CvSelf,
    MeetingAdmin,
    OpenJob,
    OwnApplication,
    ReferrerAwaiting,
    ReferrerJob,
    ReferrerSelf,
    SchedulingSelf,
    ThreadSummary,
)
from app.services.assistant.topics import Entity, Topic
from app.services.errors import Forbidden, NotFound
from app.services.guidance import CvGuidanceView
from app.services.matching import MatchAdminView, MatchSelfView, NotConfirmed
from app.services.model_client import Lang
from app.services.session import Role, Session

LOCAL_TZ = ZoneInfo("Asia/Jerusalem")
# Items kept per list, so a context stays short and an Answer stays readable.
MAX_ITEMS = 10

# Frontend pages, fixed here and never taken from model output (3.4).
ROUTES = {
    "home": "/home",
    "candidate_register": "/candidate/register",
    "candidate_profile": "/candidate/profile",
    "candidate_cv": "/candidate/cv",
    "candidate_file": "/candidate/file",
    "candidate_scheduling": "/candidate/scheduling",
    "candidate_jobs": "/candidate/jobs",
    "candidate_applications": "/candidate/applications",
    "candidate_matches": "/candidate/matches",
    "candidate_threads": "/candidate/threads",
    "referrer_profile": "/referrer/profile",
    "referrer_jobs": "/referrer/jobs",
    "referrer_threads": "/referrer/threads",
    "admin_home": "/admin",
    "admin_new_registrations": "/admin/new-registrations",
    "admin_review": "/admin/review",
    "admin_referrers": "/admin/referrers",
    "admin_scheduling": "/admin/scheduling",
    "admin_jobs": "/admin/jobs",
    "admin_applications": "/admin/applications",
}

# Where a Candidate goes next for each lifecycle state, as the home page does.
NEXT_STEP_ROUTE = {
    "Registered": ROUTES["candidate_profile"],
    "Under_Review": ROUTES["candidate_cv"],
    "One_on_One_Scheduled": ROUTES["candidate_scheduling"],
    "Approved_Active": ROUTES["candidate_jobs"],
    "Placed": ROUTES["candidate_file"],
    "Declined": ROUTES["candidate_profile"],
}


def candidate_job_route(job_id: Any) -> str:
    return f"/candidate/jobs/{job_id}"


def admin_ranking_route(job_id: Any) -> str:
    return f"/admin/jobs/{job_id}/ranking"


def admin_candidate_route(record_id: Any) -> str:
    return f"/admin/candidates/{record_id}"


@dataclass(frozen=True)
class Fact:
    id: str
    topic: Topic
    label: str
    value: str
    route: str | None


@dataclass(frozen=True)
class ContextPack:
    facts: tuple[Fact, ...]
    unavailable: tuple[Topic, ...]
    # Candidate record ids and job ids the Facts came from, for the invocation log.
    record_ids: tuple[str, ...] = ()
    job_ids: tuple[str, ...] = ()


# --- what the builder needs from its collaborators -----------------------------------


class CandidateReads(Protocol):
    async def me(self, token: str) -> CandidateSelf | None: ...
    async def my_cv(self, token: str) -> CvSelf | None: ...
    async def my_scheduling(self, token: str) -> SchedulingSelf | None: ...
    async def my_threads(self, token: str) -> list[ThreadSummary]: ...
    async def admin_candidates(
        self,
        token: str,
        *,
        state: str | None = None,
        name_contains: str | None = None,
        limit: int = 25,
    ) -> CandidatePage: ...
    async def admin_review_queue(self, token: str) -> list[CandidateListItem]: ...
    async def admin_meetings_on(
        self, token: str, *, day: date, utc_offset_minutes: int
    ) -> list[MeetingAdmin]: ...
    async def admin_pending_outcomes(self, token: str) -> list[MeetingAdmin]: ...
    async def admin_file(
        self, token: str, record_id: uuid.UUID
    ) -> CandidateFileForAssistant | None: ...


class JobReads(Protocol):
    async def open_jobs(self, token: str, *, query: str | None = None) -> list[OpenJob]: ...
    async def referrer_jobs(self, token: str) -> list[ReferrerJob]: ...
    async def referrer_threads(self, token: str) -> list[ThreadSummary]: ...
    async def admin_jobs(
        self, token: str, *, status: str | None = None, query: str | None = None
    ) -> list[AdminJob]: ...


class ApplicationReads(Protocol):
    async def own_applications(self, token: str) -> list[OwnApplication]: ...
    async def admin_applications(
        self,
        token: str,
        *,
        needs_attention: bool | None = None,
        job_id: uuid.UUID | None = None,
    ) -> AdminApplicationPage: ...


class IdentityReads(Protocol):
    async def my_referrer_profile(self, token: str) -> ReferrerSelf | None: ...
    async def referrers_awaiting(self, token: str) -> list[ReferrerAwaiting]: ...


class MatchReads(Protocol):
    async def list_self(
        self, *, session: Session, language: Lang = ...
    ) -> list[MatchSelfView] | NotConfirmed: ...
    async def get_self(
        self, *, session: Session, job_id: str, language: Lang = ...
    ) -> MatchSelfView | NotConfirmed: ...
    async def ranking(
        self, *, session: Session, job_id: str, band: Any = None, language: Lang = ...
    ) -> list[MatchAdminView]: ...
    async def candidate_matches(
        self, *, session: Session, record_id: str, language: Lang = ...
    ) -> list[MatchAdminView]: ...


class GuidanceReads(Protocol):
    async def get_self(
        self, *, session: Session, job_id: str | None, language: Lang = ...
    ) -> CvGuidanceView | NotConfirmed: ...


# --- building -------------------------------------------------------------------------


@dataclass
class _Collector:
    topic: Topic
    facts: list[Fact] = field(default_factory=list)
    record_ids: set[str] = field(default_factory=set)
    job_ids: set[str] = field(default_factory=set)

    def add(self, key: str, label: str, value: Any, route: str | None) -> None:
        if value is None or value == "" or value == []:
            return
        text = ", ".join(map(str, value)) if isinstance(value, list | tuple) else str(value)
        self.facts.append(
            Fact(
                id=f"{self.topic.value}.{key}",
                topic=self.topic,
                label=label,
                value=text,
                route=route,
            )
        )


def _day(moment: datetime) -> str:
    return moment.astimezone(LOCAL_TZ).date().isoformat()


def _time(moment: datetime) -> str:
    return moment.astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M")


class ContextBuilder:
    def __init__(
        self,
        *,
        candidates: CandidateReads,
        jobs: JobReads,
        applications: ApplicationReads,
        identity: IdentityReads,
        matches: MatchReads,
        guidance: GuidanceReads,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._candidates = candidates
        self._jobs = jobs
        self._applications = applications
        self._identity = identity
        self._matches = matches
        self._guidance = guidance
        self._clock = clock

    async def build(
        self,
        *,
        session: Session,
        token: str,
        topics: Sequence[Topic],
        mentions: dict[Entity, str] | None = None,
        language: Lang,
    ) -> ContextPack:
        mentions = mentions or {}
        facts: list[Fact] = []
        unavailable: list[Topic] = []
        record_ids: set[str] = set()
        job_ids: set[str] = set()
        for topic in topics:
            out = _Collector(topic)
            try:
                await self._fill(
                    out, session=session, token=token, mentions=mentions, language=language
                )
            except SourceUnavailable:
                unavailable.append(topic)
                continue
            except (SourceRefused, NotFound, Forbidden):
                # Not the Asker's to read, or gone (this service's own MatchService
                # answers so for a job or record without a result): no Facts.
                continue
            facts.extend(out.facts)
            record_ids |= out.record_ids
            job_ids |= out.job_ids
        return ContextPack(
            facts=tuple(facts),
            unavailable=tuple(unavailable),
            record_ids=tuple(sorted(record_ids)),
            job_ids=tuple(sorted(job_ids)),
        )

    # Each Topic has exactly one filler; a Topic without one adds no Facts.
    async def _fill(
        self,
        out: _Collector,
        *,
        session: Session,
        token: str,
        mentions: dict[Entity, str],
        language: Lang,
    ) -> None:
        fillers: dict[Topic, Callable[[], Awaitable[None]]] = {
            Topic.MY_STATUS: lambda: self._my_status(out, token, next_step=False),
            Topic.MY_NEXT_STEP: lambda: self._my_status(out, token, next_step=True),
            Topic.MY_PROFILE: lambda: self._my_profile(out, token),
            Topic.MY_CV: lambda: self._my_cv(out, token),
            Topic.MY_APPLICATIONS: lambda: self._my_applications(out, token),
            Topic.MY_MATCHES: lambda: self._my_matches(out, session, token, mentions, language),
            Topic.MY_GUIDANCE: lambda: self._my_guidance(out, session, token, mentions, language),
            Topic.MY_MEETING: lambda: self._my_meeting(out, token),
            Topic.OPEN_JOBS: lambda: self._open_jobs(out, token, mentions),
            Topic.MY_THREADS: lambda: self._my_threads(out, session, token),
            Topic.MY_REFERRER_STATUS: lambda: self._referrer_status(out, token),
            Topic.MY_REFERRAL_JOBS: lambda: self._referral_jobs(out, token, counts=False),
            Topic.MY_REFERRAL_COUNTS: lambda: self._referral_jobs(out, token, counts=True),
            Topic.QUEUES: lambda: self._queues(out, token),
            Topic.NEW_REGISTRATIONS: lambda: self._new_registrations(out, token),
            Topic.REVIEW_QUEUE: lambda: self._review_queue(out, token),
            Topic.REFERRERS_PENDING: lambda: self._referrers_pending(out, token),
            Topic.MEETINGS: lambda: self._meetings_today(out, token),
            Topic.PENDING_WRITE_UPS: lambda: self._pending_write_ups(out, token),
            Topic.JOBS: lambda: self._admin_jobs(out, token),
            Topic.JOB_RANKING: lambda: self._job_ranking(out, session, token, mentions, language),
            Topic.APPLICATIONS: lambda: self._admin_applications(out, token),
            Topic.CANDIDATE_SUMMARY: lambda: self._candidate_summary(out, session, token, mentions),
            Topic.CANDIDATE_MATCHES: lambda: self._candidate_matches(
                out, session, token, mentions, language
            ),
        }
        filler = fillers.get(out.topic)
        if filler is not None:
            await filler()

    # --- entity resolution, only against lists the Asker can read -------------------

    async def resolve_job(self, *, session: Session, token: str, mention: str) -> str | None:
        wanted = mention.strip().casefold()
        if not wanted:
            return None
        titles: list[tuple[str, str]]
        if session.role is Role.HL_ADMIN:
            titles = [
                (str(j.id), j.title) for j in await self._jobs.admin_jobs(token, query=mention)
            ]
        elif session.role is Role.CANDIDATE:
            titles = [
                (str(j.id), j.title) for j in await self._jobs.open_jobs(token, query=mention)
            ]
        else:
            return None
        exact = [job_id for job_id, title in titles if title.casefold() == wanted]
        partial = [job_id for job_id, title in titles if wanted in title.casefold()]
        chosen = exact or partial
        return chosen[0] if len(chosen) == 1 else None

    async def resolve_candidate(self, *, session: Session, token: str, mention: str) -> str | None:
        if session.role is not Role.HL_ADMIN or not mention.strip():
            return None
        page = await self._candidates.admin_candidates(token, name_contains=mention.strip())
        return str(page.items[0].id) if len(page.items) == 1 else None

    async def _entity(
        self, entity: Entity, *, session: Session, token: str, mentions: dict[Entity, str]
    ) -> str | None:
        mention = mentions.get(entity)
        if mention is None:
            return None
        if entity is Entity.JOB:
            return await self.resolve_job(session=session, token=token, mention=mention)
        return await self.resolve_candidate(session=session, token=token, mention=mention)

    # --- Candidate ---------------------------------------------------------------------

    async def _my_status(self, out: _Collector, token: str, *, next_step: bool) -> None:
        me = await self._candidates.me(token)
        if me is None:
            out.add("state", "candidate.state", "not_registered", ROUTES["candidate_register"])
            return
        out.add("state", "candidate.state", me.lifecycle_state, ROUTES["home"])
        if next_step:
            out.add(
                "next_page",
                "candidate.next_step",
                me.lifecycle_state,
                NEXT_STEP_ROUTE.get(me.lifecycle_state, ROUTES["home"]),
            )

    async def _my_profile(self, out: _Collector, token: str) -> None:
        me = await self._candidates.me(token)
        if me is None:
            out.add("state", "candidate.state", "not_registered", ROUTES["candidate_register"])
            return
        route = ROUTES["candidate_profile"]
        out.add("name", "profile.full_name", me.full_name, route)
        out.add("location", "profile.location", me.location, route)
        out.add("years", "profile.years_experience", me.years_experience, route)
        out.add("title", "profile.desired_title", me.desired_title, route)
        out.add("skills", "profile.key_skills", me.key_skills, route)
        out.add("languages", "profile.preferred_languages", me.preferred_languages, route)

    async def _my_cv(self, out: _Collector, token: str) -> None:
        cv = await self._candidates.my_cv(token)
        route = ROUTES["candidate_cv"]
        if cv is None or not cv.versions:
            out.add("status", "cv.status", "none_uploaded", route)
            return
        current = next((v for v in cv.versions if v.is_current), cv.versions[0])
        out.add("status", "cv.status", current.parse_status, route)
        out.add(
            "confirmed",
            "cv.confirmed_on",
            _day(current.confirmed_at) if current.confirmed_at else None,
            route,
        )
        for key, value in sorted((cv.current_facts or {}).items())[:MAX_ITEMS]:
            out.add(f"fact.{key}", f"cv.fact.{key}", value, route)

    async def _my_applications(self, out: _Collector, token: str) -> None:
        apps = await self._applications.own_applications(token)
        route = ROUTES["candidate_applications"]
        out.add("count", "applications.count", len(apps), route)
        for i, app in enumerate(apps[:MAX_ITEMS]):
            out.job_ids.add(str(app.job_id))
            title = app.job.title if app.job else None
            out.add(f"{i}.job", "application.job", title, route)
            out.add(
                f"{i}.company",
                "application.company",
                app.job.company_name if app.job else None,
                route,
            )
            out.add(f"{i}.status", "application.status", app.status, route)
            out.add(f"{i}.changed", "application.changed_on", _day(app.status_changed_at), route)

    def _match_facts(self, out: _Collector, view: MatchSelfView, prefix: str) -> None:
        route = ROUTES["candidate_matches"]
        out.job_ids.add(view.job.job_id)
        out.add(f"{prefix}.job", "match.job", view.job.title, route)
        out.add(f"{prefix}.score", "match.score", view.score, route)
        out.add(f"{prefix}.band", "match.band", view.band.value, route)
        out.add(f"{prefix}.reason", "match.reason", view.explanation.get("reason"), route)

    async def _my_matches(
        self,
        out: _Collector,
        session: Session,
        token: str,
        mentions: dict[Entity, str],
        language: Lang,
    ) -> None:
        job_id = await self._entity(Entity.JOB, session=session, token=token, mentions=mentions)
        if job_id is not None:
            one = await self._matches.get_self(session=session, job_id=job_id, language=language)
            if isinstance(one, NotConfirmed):
                out.add("not_confirmed", "match.cv_not_confirmed", "true", ROUTES["candidate_cv"])
                return
            self._match_facts(out, one, "0")
            return
        many = await self._matches.list_self(session=session, language=language)
        if isinstance(many, NotConfirmed):
            out.add("not_confirmed", "match.cv_not_confirmed", "true", ROUTES["candidate_cv"])
            return
        out.add("count", "match.count", len(many), ROUTES["candidate_matches"])
        for i, view in enumerate(many[:MAX_ITEMS]):
            self._match_facts(out, view, str(i))

    async def _my_guidance(
        self,
        out: _Collector,
        session: Session,
        token: str,
        mentions: dict[Entity, str],
        language: Lang,
    ) -> None:
        job_id = await self._entity(Entity.JOB, session=session, token=token, mentions=mentions)
        view = await self._guidance.get_self(session=session, job_id=job_id, language=language)
        route = ROUTES["candidate_matches"]
        if isinstance(view, NotConfirmed):
            out.add("not_confirmed", "guidance.cv_not_confirmed", "true", ROUTES["candidate_cv"])
            return
        if view.job is not None:
            out.add("job", "guidance.job", view.job.title, route)
        for i, item in enumerate(view.items[:MAX_ITEMS]):
            out.add(f"{i}.tip", "guidance.tip", item.get("title"), route)
            out.add(f"{i}.why", "guidance.why", item.get("why"), route)

    async def _my_meeting(self, out: _Collector, token: str) -> None:
        request = await self._candidates.my_scheduling(token)
        route = ROUTES["candidate_scheduling"]
        if request is None:
            out.add("status", "meeting.request_status", "none", route)
            return
        out.add("status", "meeting.request_status", request.status, route)
        out.add("format", "meeting.format", request.format.kind, route)
        if request.meeting is not None:
            out.add("meeting_status", "meeting.status", request.meeting.status, route)
            out.add("meeting_start", "meeting.start", _time(request.meeting.start), route)
            out.add(
                "meeting_minutes",
                "meeting.duration_minutes",
                request.meeting.duration_minutes,
                route,
            )
        for i, slot in enumerate(request.slots[:MAX_ITEMS]):
            out.add(f"slot.{i}", "meeting.proposed_slot", _time(slot.start), route)

    async def _open_jobs(self, out: _Collector, token: str, mentions: dict[Entity, str]) -> None:
        jobs = await self._jobs.open_jobs(token, query=mentions.get(Entity.JOB))
        out.add("count", "jobs.open_count", len(jobs), ROUTES["candidate_jobs"])
        for i, job in enumerate(jobs[:MAX_ITEMS]):
            route = candidate_job_route(job.id)
            out.job_ids.add(str(job.id))
            out.add(f"{i}.title", "job.title", job.title, route)
            out.add(f"{i}.company", "job.company", job.company_name, route)
            out.add(f"{i}.location", "job.location", job.location, route)
            out.add(f"{i}.seniority", "job.seniority", job.seniority, route)
            out.add(f"{i}.expiry", "job.expiry", job.expiry_date.isoformat(), route)
            out.add(f"{i}.referral", "job.referral_available", job.referral_available, route)

    async def _my_threads(self, out: _Collector, session: Session, token: str) -> None:
        if session.role is Role.REFERRER:
            threads, route = await self._jobs.referrer_threads(token), ROUTES["referrer_threads"]
        else:
            threads, route = await self._candidates.my_threads(token), ROUTES["candidate_threads"]
        out.add("count", "threads.count", len(threads), route)
        for i, thread in enumerate(threads[:MAX_ITEMS]):
            out.add(f"{i}.subject", "thread.subject", thread.subject, route)
            out.add(f"{i}.last", "thread.last_message_on", _day(thread.last_message_at), route)

    # --- Referrer ------------------------------------------------------------------------

    async def _referrer_status(self, out: _Collector, token: str) -> None:
        me = await self._identity.my_referrer_profile(token)
        route = ROUTES["referrer_profile"]
        out.add("state", "referrer.state", me.approval_state if me else "no_profile", route)

    async def _referral_jobs(self, out: _Collector, token: str, *, counts: bool) -> None:
        jobs = await self._jobs.referrer_jobs(token)
        route = ROUTES["referrer_jobs"]
        out.add("count", "referral_jobs.count", len(jobs), route)
        for i, job in enumerate(jobs[:MAX_ITEMS]):
            out.job_ids.add(str(job.id))
            out.add(f"{i}.title", "job.title", job.title, route)
            if counts:
                value = job.referral_count.count if job.referral_count.available else "unavailable"
                out.add(f"{i}.referred", "job.referred_count", value, route)
            else:
                out.add(f"{i}.status", "job.status", job.status, route)
                out.add(f"{i}.expiry", "job.expiry", job.expiry_date.isoformat(), route)

    # --- HL_Admin ------------------------------------------------------------------------

    async def _queues(self, out: _Collector, token: str) -> None:
        registered = await self._candidates.admin_candidates(token, state="Registered", limit=1)
        review = await self._candidates.admin_review_queue(token)
        referrers = await self._identity.referrers_awaiting(token)
        write_ups = await self._candidates.admin_pending_outcomes(token)
        out.add(
            "new_registrations",
            "queue.new_registrations",
            registered.total,
            ROUTES["admin_new_registrations"],
        )
        out.add("review", "queue.review", len(review), ROUTES["admin_review"])
        out.add("referrers", "queue.referrers_pending", len(referrers), ROUTES["admin_referrers"])
        out.add("write_ups", "queue.write_ups_pending", len(write_ups), ROUTES["admin_scheduling"])

    def _people(self, out: _Collector, people: Sequence[CandidateListItem], route: str) -> None:
        for i, person in enumerate(people[:MAX_ITEMS]):
            out.record_ids.add(str(person.id))
            out.add(
                f"{i}.name", "candidate.name", person.full_name, admin_candidate_route(person.id)
            )
            out.add(f"{i}.state", "candidate.state", person.lifecycle_state, route)
            out.add(f"{i}.since", "candidate.registered_on", _day(person.created_at), route)

    async def _new_registrations(self, out: _Collector, token: str) -> None:
        page = await self._candidates.admin_candidates(token, state="Registered")
        route = ROUTES["admin_new_registrations"]
        out.add("count", "new_registrations.count", page.total, route)
        self._people(out, page.items, route)

    async def _review_queue(self, out: _Collector, token: str) -> None:
        people = await self._candidates.admin_review_queue(token)
        route = ROUTES["admin_review"]
        out.add("count", "review_queue.count", len(people), route)
        self._people(out, people, route)

    async def _referrers_pending(self, out: _Collector, token: str) -> None:
        referrers = await self._identity.referrers_awaiting(token)
        route = ROUTES["admin_referrers"]
        out.add("count", "referrers_pending.count", len(referrers), route)
        for i, referrer in enumerate(referrers[:MAX_ITEMS]):
            out.add(f"{i}.name", "referrer.name", referrer.full_name, route)
            out.add(f"{i}.company", "referrer.company", referrer.company_name, route)
            out.add(f"{i}.since", "referrer.submitted_on", _day(referrer.created_at), route)

    def _meetings(self, out: _Collector, meetings: Sequence[MeetingAdmin]) -> None:
        route = ROUTES["admin_scheduling"]
        out.add("count", "meetings.count", len(meetings), route)
        for i, meeting in enumerate(meetings[:MAX_ITEMS]):
            out.record_ids.add(str(meeting.record_id))
            out.add(f"{i}.start", "meeting.start", _time(meeting.start), route)
            out.add(f"{i}.status", "meeting.status", meeting.status, route)
            out.add(
                f"{i}.candidate",
                "meeting.candidate_page",
                str(meeting.record_id),
                admin_candidate_route(meeting.record_id),
            )

    async def _meetings_today(self, out: _Collector, token: str) -> None:
        now = self._clock().astimezone(LOCAL_TZ)
        offset = now.utcoffset()
        minutes = int(offset.total_seconds() // 60) if offset is not None else 0
        self._meetings(
            out,
            await self._candidates.admin_meetings_on(
                token, day=now.date(), utc_offset_minutes=minutes
            ),
        )

    async def _pending_write_ups(self, out: _Collector, token: str) -> None:
        self._meetings(out, await self._candidates.admin_pending_outcomes(token))

    async def _admin_jobs(self, out: _Collector, token: str) -> None:
        jobs = await self._jobs.admin_jobs(token)
        route = ROUTES["admin_jobs"]
        out.add("count", "jobs.count", len(jobs), route)
        for i, job in enumerate(jobs[:MAX_ITEMS]):
            out.job_ids.add(str(job.id))
            out.add(f"{i}.title", "job.title", job.title, admin_ranking_route(job.id))
            out.add(f"{i}.status", "job.status", job.status, route)
            out.add(f"{i}.source", "job.source", job.source, route)
            out.add(f"{i}.expiry", "job.expiry", job.expiry_date.isoformat(), route)

    async def _job_ranking(
        self,
        out: _Collector,
        session: Session,
        token: str,
        mentions: dict[Entity, str],
        language: Lang,
    ) -> None:
        job_id = await self._entity(Entity.JOB, session=session, token=token, mentions=mentions)
        if job_id is None:
            out.add("job", "ranking.job_not_found", "true", ROUTES["admin_jobs"])
            return
        out.job_ids.add(job_id)
        route = admin_ranking_route(job_id)
        ranking = await self._matches.ranking(session=session, job_id=job_id, language=language)
        out.add("count", "ranking.count", len(ranking), route)
        for i, view in enumerate(ranking[:MAX_ITEMS]):
            out.record_ids.add(view.record_id)
            out.add(f"{i}.name", "ranking.name", view.full_name, route)
            out.add(f"{i}.band", "ranking.band", view.band.value, route)
            out.add(f"{i}.score", "ranking.score", view.score, route)

    async def _admin_applications(self, out: _Collector, token: str) -> None:
        page = await self._applications.admin_applications(token, needs_attention=True)
        route = ROUTES["admin_applications"]
        out.add("active", "applications.active_count", page.active_count, route)
        out.add("attention", "applications.needs_attention_count", len(page.items), route)
        for i, app in enumerate(page.items[:MAX_ITEMS]):
            out.job_ids.add(str(app.job_id))
            if app.candidate is not None:
                out.record_ids.add(str(app.candidate.record_id))
                out.add(f"{i}.candidate", "application.candidate", app.candidate.full_name, route)
            out.add(f"{i}.job", "application.job", app.job.title if app.job else None, route)
            out.add(f"{i}.status", "application.status", app.status, route)
            out.add(f"{i}.changed", "application.changed_on", _day(app.status_changed_at), route)

    async def _candidate_summary(
        self, out: _Collector, session: Session, token: str, mentions: dict[Entity, str]
    ) -> None:
        record_id = await self._entity(
            Entity.CANDIDATE, session=session, token=token, mentions=mentions
        )
        if record_id is None:
            out.add("candidate", "candidate.not_found", "true", "/admin/candidates")
            return
        file = await self._candidates.admin_file(token, uuid.UUID(record_id))
        if file is None:
            out.add("candidate", "candidate.not_found", "true", "/admin/candidates")
            return
        out.record_ids.add(record_id)
        route = admin_candidate_route(record_id)
        record = file.record
        out.add("name", "candidate.name", record.full_name, route)
        out.add("state", "candidate.state", record.lifecycle_state, route)
        out.add("location", "profile.location", record.location, route)
        out.add("years", "profile.years_experience", record.years_experience, route)
        out.add("title", "profile.desired_title", record.desired_title, route)
        out.add("skills", "profile.key_skills", record.key_skills, route)
        for key, value in sorted((file.cv.current_facts or {}).items())[:MAX_ITEMS]:
            out.add(f"fact.{key}", f"cv.fact.{key}", value, route)
        for i, entry in enumerate(file.timeline[-5:]):
            out.add(
                f"timeline.{i}",
                "timeline.event",
                f"{entry.event_type} {entry.to_state or ''}".strip(),
                route,
            )
            out.add(f"timeline.{i}.on", "timeline.on", _day(entry.created_at), route)

    async def _candidate_matches(
        self,
        out: _Collector,
        session: Session,
        token: str,
        mentions: dict[Entity, str],
        language: Lang,
    ) -> None:
        record_id = await self._entity(
            Entity.CANDIDATE, session=session, token=token, mentions=mentions
        )
        if record_id is None:
            out.add("candidate", "candidate.not_found", "true", "/admin/candidates")
            return
        out.record_ids.add(record_id)
        route = admin_candidate_route(record_id)
        views = await self._matches.candidate_matches(
            session=session, record_id=record_id, language=language
        )
        out.add("count", "match.count", len(views), route)
        for i, view in enumerate(views[:MAX_ITEMS]):
            if view.job is not None:
                out.job_ids.add(view.job.job_id)
                out.add(f"{i}.job", "match.job", view.job.title, route)
            out.add(f"{i}.band", "match.band", view.band.value, route)
            out.add(f"{i}.score", "match.score", view.score, route)
