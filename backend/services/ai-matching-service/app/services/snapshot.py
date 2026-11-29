"""SnapshotSync: ai-matching-service's own copy of the inputs it matches on.

Snapshots are filled only through the typed clients: eligible profiles (C1),
AI-usable notes (C2) and jobs (C4). This service never reads another service's
database, and nothing else writes these rows (design "Data ownership").

What a Candidate_Snapshot can hold is decided by ``build_candidate``, a pure
function of an ``EligibleProfile`` and a ``NotesRead``:

* no contact detail: C1 already leaves them out, and facts are filtered again
  here by name and by value, so a provider that names such a field differently
  still has a second filter to pass (NFR 1.3);
* no human-only note: the only notes type is ``NotesRead``, which the notes
  client fills from the AI_Notes_Contract alone (6.1);
* ``eligible`` only for a record that is not Declined and has Confirmed_CV_Facts,
  so a parsed-but-unconfirmed CV never reaches search or scoring (4.3, 5.9).

When an input identifier changes (the facts version, the notes fingerprint, the
job version) the results computed from the old one are marked Stale; they keep
being served, labelled, until the recompute replaces them (7.4, 7.5).
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate_profiles import CandidateProfileClient, EligibleProfile
from app.clients.jobs import OPEN_STATUS, JobClient, JobRead
from app.clients.notes import NotesClient, NotesRead
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.cv_guidance import CvGuidance
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.services.job_alert_rules import is_eligible
from app.services.job_alert_settings import ensure_setting_row
from app.services.phone import is_phone
from app.services.skills import find_skills, fold, normalize, normalize_location

DECLINED = "Declined"
# Status given to a job the source no longer returns: it must not be scored (1.10).
CLOSED_STATUS = "Closed"

# The same rule candidate-service applies before exporting facts, repeated here
# on purpose; plus a check on the value itself, for a field named unexpectedly.
_CONTACT_FACT_NAME = re.compile(
    r"e[-_]?mail|phone|mobile|telephone|whatsapp|address|url|link|github|website|contact", re.I
)
_EMAIL_VALUE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL_VALUE = re.compile(r"(?:https?://|www\.)\S+|(?:linkedin|github)\.com/\S+", re.I)
_PROFILE_SEARCH_FIELDS = ("full_name", "location", "desired_title", "summary")


class SnapshotEmbeddings(Protocol):
    """The logged embedding client, as SnapshotSync uses it."""

    async def embed(
        self,
        texts: list[str],
        *,
        record_id: str | None = None,
        job_id: str | None = None,
        query: str | None = None,
    ) -> list[list[float]]: ...


@dataclass(frozen=True)
class CandidateValues:
    """Everything of a Candidate_Snapshot except its embedding and timestamp."""

    record_id: str
    account_identifier: str
    lifecycle_state: str
    eligible: bool
    facts_version_id: str | None
    profile: dict[str, Any]
    facts: dict[str, Any]
    skills: list[str]
    location_norm: str | None
    years_experience: int | None
    search_text: str
    notes_fingerprint: str

    @property
    def embedding_input(self) -> str:
        """The text that is embedded: exactly the searchable text, nothing more."""
        return self.search_text


@dataclass(frozen=True)
class JobValues:
    job_id: str
    version: int
    status: str
    title: str
    company_name: str
    location: str | None
    remote: str | None
    employment_type: str | None
    seniority: str | None
    description: str
    required_skills: list[str]
    nice_to_have_skills: list[str]

    @property
    def embedding_input(self) -> str:
        skills = ", ".join([*self.required_skills, *self.nice_to_have_skills])
        return " \n".join(part for part in (self.title, self.description, skills) if part)


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, Mapping):
        return ", ".join(_text(item) for item in value.values())
    if isinstance(value, Sequence):
        return ", ".join(_text(item) for item in value)
    return ""


def _is_contact_value(text: str) -> bool:
    stripped = text.strip()
    # A range of years ("2021-2026") is a date, not a phone number (issue #82).
    return is_phone(stripped) or any(
        pattern.fullmatch(stripped) for pattern in (_EMAIL_VALUE, _URL_VALUE)
    )


def matching_facts(facts: Mapping[str, Any] | None) -> dict[str, Any]:
    """The confirmed facts a snapshot may hold: none that is a contact detail."""
    return {
        name: value
        for name, value in (facts or {}).items()
        if not _CONTACT_FACT_NAME.search(name) and not _is_contact_value(_text(value))
    }


def build_candidate(profile: EligibleProfile, notes: NotesRead) -> CandidateValues:
    """The snapshot values for one profile and its AI-usable notes. Pure.

    ``notes`` must be the ``NotesRead`` of the same record; nothing else can add a
    note to ``search_text`` or to the skill list.
    """
    if notes.record_id != profile.record_id:
        raise ValueError("the notes belong to another candidate")
    facts = matching_facts(profile.facts)
    fields = profile.profile.model_dump()
    fact_texts = {name: text for name in sorted(facts) if (text := _text(facts[name]))}
    profile_texts = {
        "key_skills": _text(fields.get("key_skills")),
        "desired_title": _text(fields.get("desired_title")),
        "summary": _text(fields.get("summary")),
    }
    note_texts = [note.text for note in sorted(notes.notes, key=lambda item: item.note_id)]
    found = find_skills({**fact_texts, **profile_texts}, "")
    for text in note_texts:
        found += find_skills({}, text)
    skills = sorted({item.skill for item in found})
    location_norm = normalize_location(profile.profile.location)
    search_parts = [_text(fields.get(name)) for name in _PROFILE_SEARCH_FIELDS]
    search_parts += [profile_texts["key_skills"], *fact_texts.values(), *note_texts]
    # The canonical tokens are searchable text too, so a query for "kubernetes"
    # finds a profile that says "k8s" or writes it in Hebrew or Arabic (5.5).
    search_parts += [" ".join(skills), location_norm or ""]
    return CandidateValues(
        record_id=profile.record_id,
        account_identifier=profile.account_identifier,
        lifecycle_state=profile.lifecycle_state,
        eligible=profile.lifecycle_state != DECLINED and profile.facts_version_id is not None,
        facts_version_id=profile.facts_version_id,
        profile=fields,
        facts=facts,
        skills=skills,
        location_norm=location_norm,
        years_experience=profile.profile.years_experience,
        search_text="\n".join(part for part in search_parts if part),
        notes_fingerprint=notes.fingerprint,
    )


def _canonical(skills: Sequence[str]) -> list[str]:
    """Canonical tokens, each once, in the job's order; unknown skills are kept folded."""
    return list(
        dict.fromkeys(token for skill in skills if (token := normalize(skill) or fold(skill)))
    )


def build_job(job: JobRead) -> JobValues:
    """The snapshot values for one job. Pure."""
    required = _canonical(job.required_skills)
    return JobValues(
        job_id=job.job_id,
        version=job.version,
        status=job.status,
        title=job.title,
        company_name=job.company_name,
        location=job.location,
        remote=job.remote,
        employment_type=job.employment_type,
        seniority=job.seniority,
        description=job.description,
        required_skills=required,
        # A skill that is required is not also a nice-to-have.
        nice_to_have_skills=[s for s in _canonical(job.nice_to_have_skills) if s not in required],
    )


class SnapshotSync:
    def __init__(
        self,
        db: AsyncSession,
        *,
        profiles: CandidateProfileClient,
        notes: NotesClient,
        jobs: JobClient,
        embeddings: SnapshotEmbeddings,
        clock: Any = lambda: datetime.now(UTC),
    ) -> None:
        self._db = db
        self._profiles = profiles
        self._notes = notes
        self._jobs = jobs
        self._embeddings = embeddings
        self._clock = clock

    # --- candidates -------------------------------------------------------------

    async def sync_candidate(self, record_id: str) -> CandidateSnapshot | None:
        """Refresh one candidate's snapshot from its owner.

        A record the owner no longer returns (unknown, not current or erased) has
        its snapshot and the results computed from it removed, and None is
        returned: nothing of that candidate may be served or matched again.
        """
        profile = await self._profiles.get_profile(record_id)
        if profile is None:
            await self._forget_candidate(record_id)
            await self._db.commit()
            return None
        snapshot = await self._store_candidate(profile)
        await self._db.commit()
        return snapshot

    async def sync_candidates(self, *, since: datetime | None) -> int:
        """Refresh every profile changed since ``since`` (all of them when None)."""
        count = 0
        cursor: str | None = None
        while True:
            page = await self._profiles.list_profiles(since=since, cursor=cursor)
            for profile in page.items:
                await self._store_candidate(profile)
                await self._db.commit()
                count += 1
            cursor = page.next_cursor
            if cursor is None:
                return count

    async def _store_candidate(self, profile: EligibleProfile) -> CandidateSnapshot:
        notes = await self._notes.ai_usable_notes(profile.record_id)
        values = build_candidate(profile, notes)
        [embedding] = await self._embeddings.embed(
            [values.embedding_input], record_id=values.record_id
        )
        previous = await self._db.scalar(
            select(CandidateSnapshot)
            .where(CandidateSnapshot.record_id == values.record_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        columns = {
            "account_identifier": values.account_identifier,
            "lifecycle_state": values.lifecycle_state,
            "eligible": values.eligible,
            "facts_version_id": values.facts_version_id,
            "profile": values.profile,
            "facts": values.facts,
            "skills": values.skills,
            "location_norm": values.location_norm,
            "years_experience": values.years_experience,
            "search_text": values.search_text,
            "embedding": embedding,
            "notes_fingerprint": values.notes_fingerprint,
            "synced_at": self._clock(),
        }
        inputs_changed = previous is not None and (
            previous.facts_version_id != values.facts_version_id
            or previous.notes_fingerprint != values.notes_fingerprint
            or previous.eligible != values.eligible
        )
        # ON CONFLICT covers two syncs of a new record racing each other.
        await self._db.execute(
            insert(CandidateSnapshot)
            .values(record_id=values.record_id, **columns)
            .on_conflict_do_update(index_elements=[CandidateSnapshot.record_id], set_=columns)
        )
        if inputs_changed:
            await self.mark_stale_for_candidate(values.record_id)
        snapshot = await self._db.scalar(
            select(CandidateSnapshot)
            .where(CandidateSnapshot.record_id == values.record_id)
            .execution_options(populate_existing=True)
        )
        assert snapshot is not None
        if is_eligible(snapshot):
            # Alerts default to on the first time a Candidate is eligible; an
            # existing setting, on or off, is never changed (job-alerts 4.6).
            await ensure_setting_row(
                self._db,
                account_identifier=snapshot.account_identifier,
                record_id=snapshot.record_id,
                at=self._clock(),
            )
        return snapshot

    async def _forget_candidate(self, record_id: str) -> None:
        for model in (MatchResult, CvGuidance):
            await self._db.execute(delete(model).where(model.record_id == record_id))
        await self._db.execute(
            delete(CandidateSnapshot).where(CandidateSnapshot.record_id == record_id)
        )

    async def mark_stale_for_candidate(self, record_id: str) -> int:
        """Mark every result and guidance of the candidate Stale; the number of rows changed."""
        return await self._mark_stale(MatchResult.record_id == record_id) + await self._mark_stale(
            CvGuidance.record_id == record_id, model=CvGuidance
        )

    # --- jobs -------------------------------------------------------------------

    async def sync_job(self, job_id: str) -> JobSnapshot | None:
        """Refresh one job's snapshot. A job the source no longer has is closed."""
        job = await self._jobs.get_job(job_id)
        if job is None:
            await self._close_job(job_id)
            await self._db.commit()
            return None
        snapshot = await self._store_job(job)
        await self._db.commit()
        return snapshot

    async def sync_jobs(self, *, updated_since: datetime | None) -> int:
        """Refresh the open jobs changed since ``updated_since`` (all when None).

        A full refresh also re-reads every job stored as Open that the source did
        not list, so a job that was closed or removed stops being scored.
        """
        seen: set[str] = set()
        cursor: str | None = None
        while True:
            page = await self._jobs.list_open_jobs(updated_since=updated_since, cursor=cursor)
            for job in page.items:
                await self._store_job(job)
                await self._db.commit()
                seen.add(job.job_id)
            cursor = page.next_cursor
            if cursor is None:
                break
        if updated_since is None:
            stored_open = await self._db.scalars(
                select(JobSnapshot.job_id).where(JobSnapshot.status == OPEN_STATUS)
            )
            for job_id in sorted(set(stored_open.all()) - seen):
                await self.sync_job(job_id)
        return len(seen)

    async def _store_job(self, job: JobRead) -> JobSnapshot:
        values = build_job(job)
        [embedding] = await self._embeddings.embed([values.embedding_input], job_id=values.job_id)
        previous = await self._db.scalar(
            select(JobSnapshot)
            .where(JobSnapshot.job_id == values.job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        columns = {
            "version": values.version,
            "status": values.status,
            "title": values.title,
            "company_name": values.company_name,
            "location": values.location,
            "remote": values.remote,
            "employment_type": values.employment_type,
            "seniority": values.seniority,
            "description": values.description,
            "required_skills": values.required_skills,
            "nice_to_have_skills": values.nice_to_have_skills,
            "embedding": embedding,
            "synced_at": self._clock(),
        }
        inputs_changed = previous is not None and (
            previous.version != values.version or previous.status != values.status
        )
        await self._db.execute(
            insert(JobSnapshot)
            .values(job_id=values.job_id, **columns)
            .on_conflict_do_update(index_elements=[JobSnapshot.job_id], set_=columns)
        )
        if inputs_changed:
            await self.mark_stale_for_job(values.job_id)
        snapshot = await self._db.scalar(
            select(JobSnapshot)
            .where(JobSnapshot.job_id == values.job_id)
            .execution_options(populate_existing=True)
        )
        assert snapshot is not None
        return snapshot

    async def _close_job(self, job_id: str) -> None:
        result = await self._db.execute(
            update(JobSnapshot)
            .where(JobSnapshot.job_id == job_id, JobSnapshot.status != CLOSED_STATUS)
            .values(status=CLOSED_STATUS, synced_at=self._clock())
        )
        if result.rowcount:  # type: ignore[attr-defined]
            await self.mark_stale_for_job(job_id)

    async def mark_stale_for_job(self, job_id: str) -> int:
        """Mark every result and job-specific guidance of the job Stale; rows changed."""
        return await self._mark_stale(MatchResult.job_id == job_id) + await self._mark_stale(
            CvGuidance.job_id == job_id, model=CvGuidance
        )

    async def _mark_stale(self, condition: Any, *, model: Any = MatchResult) -> int:
        result = await self._db.execute(
            update(model).where(condition, model.stale.is_(False)).values(stale=True)
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]
