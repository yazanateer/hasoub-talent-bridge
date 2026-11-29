"""GuidanceService: CV_Guidance for a candidate, general or for one job (Requirement 3).

What to suggest is decided here, deterministically, from the candidate's own
snapshot and the open jobs. The model only words the suggestions, and grounding
drops any tip that does not point at the candidate's own data or at a gap of the
list it was given (2.2, 3.3).

Guidance is Candidate-facing, so it is built without notes: ``ProfileFacts`` has
no field for them and the guarded model client refuses note evidence (3.7, 6.3).

For one job the tips lead with that job's missing required skills, then the
skills of that job the candidate only lists, then nice-to-have gaps (3.4). The
general guidance uses the required skills that most open jobs ask for, every
skill the candidate only lists and the missing profile sections. A job's tips
leave out that general advice, which the page already shows above the jobs, so
each job adds only what is particular to it; no list holds the same tip twice
(issue #82).
"""

import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import OPEN_STATUS
from app.clients.notes import NotesRead
from app.core.config import BandThresholds
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.cv_guidance import CvGuidance
from app.models.job_snapshot import JobSnapshot
from app.services.errors import Forbidden, NotFound
from app.services.grounding import GuidanceItem
from app.services.matching import APPROVED_ACTIVE, JobSummary, NotConfirmed
from app.services.model_client import (
    DEFAULT_LANGUAGE,
    LANGUAGES,
    MAX_GUIDANCE_ITEMS,
    Lang,
    ListedSkill,
    ProfileFacts,
)
from app.services.scorer import EvidenceRef, Gap, evidence_by_skill, score
from app.services.session import Role, Session
from app.services.skills import strength_of_field

# How many of the most requested missing skills the general guidance names.
GENERAL_GAP_LIMIT = 3
_PROFILE_FIELDS = ("key_skills", "desired_title", "summary")
# Fact names that show a profile section exists.
_SECTION_HINTS = {
    "education": ("education", "degree", "course", "bootcamp", "certif", "academic", "thesis"),
    "projects": ("project",),
    "experience": ("experience", "work", "employment", "job", "volunteer", "intern"),
}


class GuidanceModel(Protocol):
    """The guarded model, as GuidanceService uses it (``LoggedModelClient``)."""

    async def guide(
        self,
        *,
        profile: ProfileFacts,
        gaps: Sequence[Gap],
        language: Lang,
        record_id: str,
        job_id: str | None,
    ) -> list[GuidanceItem]: ...


@dataclass(frozen=True)
class CvGuidanceView:
    job: JobSummary | None
    items: list[dict[str, Any]]
    stale: bool


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list | tuple):
        return ", ".join(_text(item) for item in value)
    if isinstance(value, bool) or value is None:
        return ""
    return str(value)


def missing_sections(candidate: CandidateSnapshot) -> tuple[str, ...]:
    """Profile sections worth a tip because the confirmed profile does not show them.

    A summary is the candidate's own field, so its absence is always known. The
    other sections are judged only when the confirmed facts describe more than a
    name and a list of skills: an extraction that returns nothing else says
    nothing about whether the CV has an education or an experience section.
    """
    missing = []
    if not _text((candidate.profile or {}).get("summary")).strip():
        missing.append("summary")
    names = [name.casefold() for name in (candidate.facts or {})]
    descriptive = [n for n in names if n != "full_name" and strength_of_field(n) != "listed"]
    if descriptive:
        for section, hints in _SECTION_HINTS.items():
            if not any(hint in name for name in names for hint in hints):
                missing.append(section)
    return tuple(missing)


def build_profile_facts(candidate: CandidateSnapshot, *, first: Sequence[str] = ()) -> ProfileFacts:
    """What the model may see of the candidate for guidance. Pure; no notes.

    ``first`` puts those skills at the head of the listed-only list, in that order.
    """
    evidence = [
        EvidenceRef("fact", name, text)
        for name in sorted(candidate.facts or {})
        if (text := _text((candidate.facts or {})[name]))
    ]
    evidence += [
        EvidenceRef("profile", name, text)
        for name in _PROFILE_FIELDS
        if (text := _text((candidate.profile or {}).get(name)))
    ]
    own = evidence_by_skill(candidate, NotesRead(record_id=candidate.record_id))
    listed = {skill: ref for skill, (strength, ref) in own.items() if strength == "listed"}
    order = [skill for skill in first if skill in listed]
    order += sorted(skill for skill in listed if skill not in order)
    return ProfileFacts(
        evidence=tuple(evidence),
        listed_only=tuple(ListedSkill(skill, listed[skill]) for skill in order),
        missing_sections=missing_sections(candidate),
    )


def for_job(profile: ProfileFacts, skills: Sequence[str]) -> ProfileFacts:
    """The part of ``profile`` particular to one job: its listed-only skills.

    Missing sections and the other listed-only skills are the same for every job;
    they belong to the general guidance, not to each job's (issue #82).
    """
    wanted = set(skills)
    return replace(
        profile,
        listed_only=tuple(item for item in profile.listed_only if item.skill in wanted),
        missing_sections=(),
    )


def distinct(items: Sequence[GuidanceItem]) -> list[GuidanceItem]:
    """The tips without repeats, renumbered from 1 in their order (issue #82).

    Two tips repeat when they are of the same kind about the same gap, field or
    section, or when they read the same.
    """
    seen: set[object] = set()
    kept: list[GuidanceItem] = []
    for item in items:
        about = (item.kind, item.gap, item.section, item.evidence.key if item.evidence else None)
        title = " ".join(item.title.casefold().split())
        if about in seen or title in seen:
            continue
        seen.update((about, title))
        kept.append(replace(item, priority=len(kept) + 1))
    return kept


def general_gaps(candidate: CandidateSnapshot, demand: Counter[str]) -> list[Gap]:
    """The required skills most open jobs ask for that the candidate does not show."""
    own = evidence_by_skill(candidate, NotesRead(record_id=candidate.record_id))
    wanted = [skill for skill, _ in sorted(demand.items(), key=lambda item: (-item[1], item[0]))]
    return [Gap(skill, "required") for skill in wanted if skill not in own][:GENERAL_GAP_LIMIT]


def _stored_items(items: list[GuidanceItem]) -> list[dict[str, Any]]:
    return [item.to_json() for item in items]


class GuidanceService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        model: GuidanceModel,
        bands: BandThresholds,
        clock: Any = lambda: datetime.now(UTC),
    ) -> None:
        self._db = db
        self._model = model
        self._bands = bands
        self._clock = clock

    # --- compute ------------------------------------------------------------------

    async def compute(self, *, record_id: str, job_id: str | None) -> CvGuidance | None:
        """Compute and store the candidate's guidance, general or for one job.

        None when there is nothing to guide on: no Confirmed_CV_Facts (3.5), a
        Declined record, or a job that is unknown or not Open. The stored guidance
        is returned as is, without a model call, when it is current.
        """
        candidate = await self._db.get(CandidateSnapshot, record_id)
        if candidate is None or not candidate.eligible or candidate.facts_version_id is None:
            return None
        job: JobSnapshot | None = None
        if job_id is not None:
            job = await self._db.get(JobSnapshot, job_id)
            if job is None or job.status != OPEN_STATUS:
                return None

        existing = await self._row(record_id, job_id)
        if (
            existing is not None
            and not existing.stale
            and existing.facts_version_id == candidate.facts_version_id
            and existing.job_version == (job.version if job else None)
        ):
            return existing

        if job is not None:
            # The candidate's own view of the job: no notes.
            own = score(candidate, job, NotesRead(record_id=record_id), self._bands)
            gaps = list(own.gaps)
            uncertain = [item.requirement for item in own.uncertainties]
            profile = for_job(build_profile_facts(candidate, first=uncertain), uncertain)
        else:
            demand = await self._demand()
            gaps = general_gaps(candidate, demand)
            requested = [skill for skill, _ in demand.most_common()]
            profile = build_profile_facts(candidate, first=requested)

        packs = []
        for language in LANGUAGES:
            items = await self._model.guide(
                profile=profile, gaps=gaps, language=language, record_id=record_id, job_id=job_id
            )
            kept = distinct(items)[:MAX_GUIDANCE_ITEMS]
            packs.append({"language": language, "items": _stored_items(kept)})

        values = {
            "items": packs,
            "facts_version_id": candidate.facts_version_id,
            "job_version": job.version if job else None,
            "stale": False,
            "computed_at": self._clock(),
        }
        await self._db.execute(
            insert(CvGuidance)
            .values(id=uuid.uuid4(), record_id=record_id, job_id=job_id, **values)
            .on_conflict_do_update(
                index_elements=[CvGuidance.record_id, CvGuidance.job_id], set_=values
            )
        )
        await self._db.commit()
        row = await self._row(record_id, job_id, refresh=True)
        assert row is not None
        return row

    async def _demand(self) -> Counter[str]:
        """How many open jobs require each skill."""
        rows = await self._db.scalars(
            select(JobSnapshot.required_skills).where(JobSnapshot.status == OPEN_STATUS)
        )
        return Counter(skill for skills in rows.all() for skill in set(skills or []))

    async def _row(
        self, record_id: str, job_id: str | None, *, refresh: bool = False
    ) -> CvGuidance | None:
        query = select(CvGuidance).where(CvGuidance.record_id == record_id)
        query = query.where(
            CvGuidance.job_id.is_(None) if job_id is None else CvGuidance.job_id == job_id
        )
        if refresh:
            query = query.execution_options(populate_existing=True)
        return await self._db.scalar(query)

    async def mark_general_stale(self) -> int:
        """Mark every general guidance Stale: what open jobs ask for has changed."""
        result = await self._db.execute(
            update(CvGuidance)
            .where(CvGuidance.job_id.is_(None), CvGuidance.stale.is_(False))
            .values(stale=True)
        )
        await self._db.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    # --- Candidate read -----------------------------------------------------------

    async def get_self(
        self, *, session: Session, job_id: str | None, language: Lang = DEFAULT_LANGUAGE
    ) -> CvGuidanceView | NotConfirmed:
        """The caller's own guidance, served from storage; never another candidate's.

        ``NotConfirmed`` until a CV version is confirmed (3.5). Guidance that has
        not been computed yet answers with no items, marked Stale. Guidance for a
        job follows the rule for job scores: only while Approved_Active (3.8).
        """
        if session.role is not Role.CANDIDATE:
            raise Forbidden()
        candidate = await self._db.scalar(
            select(CandidateSnapshot)
            .where(CandidateSnapshot.account_identifier == session.account_identifier)
            .order_by(CandidateSnapshot.synced_at.desc())
            .limit(1)
        )
        if candidate is None or candidate.facts_version_id is None:
            return NotConfirmed()
        if not candidate.eligible:
            raise NotFound()
        summary: JobSummary | None = None
        if job_id is not None:
            job = await self._db.get(JobSnapshot, job_id)
            if job is None or candidate.lifecycle_state != APPROVED_ACTIVE:
                raise NotFound()
            summary = JobSummary(
                job_id=job.job_id,
                title=job.title,
                company_name=job.company_name,
                location=job.location,
                remote=job.remote,
                status=job.status,
            )
        row = await self._row(candidate.record_id, job_id)
        if row is None:
            return CvGuidanceView(job=summary, items=[], stale=True)
        packs = {pack["language"]: pack["items"] for pack in row.items or []}
        items = packs.get(language) or packs.get(DEFAULT_LANGUAGE) or []
        return CvGuidanceView(
            job=summary,
            items=[
                {
                    "priority": item["priority"],
                    "title": item["title"],
                    "why": item["why"],
                    "evidence": item.get("evidence"),
                }
                for item in items
            ],
            stale=row.stale,
        )
