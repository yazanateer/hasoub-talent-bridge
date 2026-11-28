"""MatchService: compute, store and serve Match_Results (Requirements 1, 3, 4, 7).

``compute`` is the only place a Suitability_Score is produced: scorer, then the
model's wording through the guarded client, then one stored row per
Candidate-Job pair carrying the identifiers of its inputs. Every read serves the
stored row; no read path can reach the model (7.3).

Two explanations are stored with each result:

* the HL_Admin's, from everything the score used, AI-usable notes included;
* the Candidate's, built as if no note existed: its Strengths, Uncertainties and
  Gaps come only from the candidate's own profile and confirmed facts. A skill
  that only an admin's note shows therefore appears to the Candidate as a Gap in
  their CV, which is true and discloses nothing internal (3.7, 6.3). The score
  and Band are the same in both.

The reason is worded once per interface language at compute time, so a page in
English, Arabic or Hebrew is served without a model call (2.5, 7.3).

The Band orders and labels; it never gates. Nothing here accepts, rejects or
hides a Candidate because of a score (4.7).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import case, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import OPEN_STATUS
from app.clients.notes import NotesClient, NotesRead
from app.core.config import BandThresholds
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.matching_enums import Band, MatchTaskKind
from app.services.errors import Forbidden, NotFound
from app.services.grounding import Explanation
from app.services.model_client import DEFAULT_LANGUAGE, LANGUAGES, Lang
from app.services.scorer import Gap, ScoreBreakdown, score
from app.services.session import Role, Session

APPROVED_ACTIVE = "Approved_Active"
# Lifecycle states that are not ranked for a job (4.3).
NOT_RANKED = ("Declined", "Placed")
# Lifecycle states in which a Candidate sees their own scores (matching-and-scoring
# 3.8 as amended by public-job-board 3.9): every state before and at approval.
# Placed and Declined see none.
MATCH_VISIBLE_STATES = frozenset(
    {"Registered", "Under_Review", "One_on_One_Scheduled", APPROVED_ACTIVE}
)

_BAND_ORDER = case(
    (MatchResult.band == Band.RECOMMENDED, 0),
    (MatchResult.band == Band.POSSIBLE_FIT, 1),
    else_=2,
)


class SnapshotOutOfDate(Exception):
    """The candidate's notes changed since the snapshot was taken; sync it first."""


class MatchExplainer(Protocol):
    """The guarded model, as MatchService uses it (``LoggedModelClient``)."""

    async def explain(
        self,
        *,
        breakdown: ScoreBreakdown,
        notes: NotesRead,
        language: Lang,
        record_id: str,
        job_id: str,
    ) -> Explanation: ...


class TaskEnqueuer(Protocol):
    """Schedules a background recompute (the worker's task service)."""

    async def enqueue(
        self, *, kind: MatchTaskKind, record_id: str | None, job_id: str | None
    ) -> None: ...


@dataclass(frozen=True)
class NotConfirmed:
    """The candidate has no Confirmed_CV_Facts yet, so there is no score (1.9)."""

    status: str = "cv_not_confirmed"


@dataclass(frozen=True)
class JobSummary:
    job_id: str
    title: str
    company_name: str
    location: str | None
    remote: str | None
    status: str


@dataclass(frozen=True)
class MatchSelfView:
    job: JobSummary
    score: int
    band: Band
    explanation: dict[str, Any]
    stale: bool
    computed_at: datetime


@dataclass(frozen=True)
class MatchAdminView:
    record_id: str
    full_name: str
    lifecycle_state: str
    score: int
    band: Band
    explanation: dict[str, Any]
    stale: bool
    computed_at: datetime
    job: JobSummary | None = None


def job_summary(job: JobSnapshot) -> JobSummary:
    return JobSummary(
        job_id=job.job_id,
        title=job.title,
        company_name=job.company_name,
        location=job.location,
        remote=job.remote,
        status=job.status,
    )


def _reason(stored: dict[str, Any], language: Lang) -> str:
    reasons = stored.get("reasons") or {}
    return str(reasons.get(language) or reasons.get(DEFAULT_LANGUAGE) or "")


def self_explanation(stored: dict[str, Any], language: Lang) -> dict[str, Any]:
    """The Candidate-facing explanation of a stored result: no note, no breakdown."""
    own = stored.get("self") or {}
    return {
        "reason": _reason(own, language),
        "strengths": own.get("strengths", []),
        "gaps": own.get("gaps", []),
        "uncertainties": own.get("uncertainties", []),
    }


def admin_explanation(
    stored: dict[str, Any], components: dict[str, Any], language: Lang
) -> dict[str, Any]:
    """The HL_Admin-facing explanation: everything the score used, with its breakdown."""
    return {
        "reason": _reason(stored, language),
        "strengths": stored.get("strengths", []),
        "gaps": stored.get("gaps", []),
        "uncertainties": stored.get("uncertainties", []),
        "components": components,
    }


def without_note_evidence(breakdown: ScoreBreakdown) -> bool:
    """True when no Strength or Uncertainty of the breakdown rests on a note."""
    refs = [item.evidence for item in breakdown.strengths]
    refs += [item.evidence for item in breakdown.uncertainties]
    return all(ref.kind != "note" for ref in refs)


class MatchService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        model: MatchExplainer,
        notes: NotesClient,
        bands: BandThresholds,
        tasks: TaskEnqueuer | None = None,
        clock: Any = lambda: datetime.now(UTC),
    ) -> None:
        self._db = db
        self._model = model
        self._notes = notes
        self._bands = bands
        self._tasks = tasks
        self._clock = clock

    # --- compute ------------------------------------------------------------------

    async def compute(self, *, record_id: str, job_id: str) -> MatchResult | None:
        """Compute and store the result of one pair; None when there is nothing to score.

        Nothing is scored for a candidate who is not eligible (no Confirmed_CV_Facts,
        or Declined) or for a job that is not Open (1.9, 1.10). When the stored
        result is current, with the same input identifiers, it is returned as is and
        the model is not called (7.7). Raises ``SnapshotOutOfDate`` when the notes
        read now differ from the snapshot's, so the caller syncs first.
        """
        candidate = await self._db.get(CandidateSnapshot, record_id)
        job = await self._db.get(JobSnapshot, job_id)
        if candidate is None or not candidate.eligible or candidate.facts_version_id is None:
            return None
        if job is None or job.status != OPEN_STATUS:
            return None
        notes = await self._notes.ai_usable_notes(record_id)
        if notes.fingerprint != candidate.notes_fingerprint:
            raise SnapshotOutOfDate(record_id)

        existing = await self._pair(record_id, job_id)
        if (
            existing is not None
            and not existing.stale
            and existing.facts_version_id == candidate.facts_version_id
            and existing.job_version == job.version
            and existing.notes_fingerprint == notes.fingerprint
        ):
            return existing

        breakdown = score(candidate, job, notes, self._bands)
        stored = await self._explain(breakdown, notes, record_id, job_id)
        if without_note_evidence(breakdown):
            stored["self"] = {key: stored[key] for key in stored}
        else:
            # The Candidate's lists rest on the Candidate's own data only; the
            # score and Band stay the real ones.
            no_notes = NotesRead(record_id=record_id)
            own = replace(
                score(candidate, job, no_notes, self._bands),
                score=breakdown.score,
                band=breakdown.band,
                components=breakdown.components,
            )
            stored["self"] = await self._explain(own, no_notes, record_id, job_id)

        values = {
            "score": breakdown.score,
            "band": breakdown.band,
            "explanation": stored,
            "components": dict(breakdown.components),
            "facts_version_id": candidate.facts_version_id,
            "job_version": job.version,
            "notes_fingerprint": notes.fingerprint,
            "stale": False,
            "computed_at": self._clock(),
            "failure_count": 0,
        }
        await self._db.execute(
            insert(MatchResult)
            .values(id=uuid.uuid4(), record_id=record_id, job_id=job_id, **values)
            .on_conflict_do_update(
                index_elements=[MatchResult.record_id, MatchResult.job_id], set_=values
            )
        )
        await self._db.commit()
        result = await self._pair(record_id, job_id, refresh=True)
        assert result is not None
        return result

    async def _explain(
        self, breakdown: ScoreBreakdown, notes: NotesRead, record_id: str, job_id: str
    ) -> dict[str, Any]:
        reasons: dict[str, str] = {}
        lists: dict[str, Any] = {}
        for language in LANGUAGES:
            explanation = await self._model.explain(
                breakdown=breakdown,
                notes=notes,
                language=language,
                record_id=record_id,
                job_id=job_id,
            )
            reasons[language] = explanation.reason
            lists = explanation.to_json()
        return {
            "reasons": reasons,
            "strengths": lists["strengths"],
            "gaps": lists["gaps"],
            "uncertainties": lists["uncertainties"],
        }

    async def _pair(
        self, record_id: str, job_id: str, *, refresh: bool = False
    ) -> MatchResult | None:
        query = select(MatchResult).where(
            MatchResult.record_id == record_id, MatchResult.job_id == job_id
        )
        if refresh:
            query = query.execution_options(populate_existing=True)
        return await self._db.scalar(query)

    async def rollback(self) -> None:
        """Abandon a computation that failed half-way, before recording the failure."""
        await self._db.rollback()

    async def mark_failed(self, *, record_id: str, job_id: str) -> int:
        """Keep the last good result, labelled Stale, and count the failure (7.6)."""
        result = await self._db.execute(
            update(MatchResult)
            .where(MatchResult.record_id == record_id, MatchResult.job_id == job_id)
            .values(stale=True, failure_count=MatchResult.failure_count + 1)
        )
        await self._db.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    # --- Candidate reads ------------------------------------------------------------

    async def _own_snapshot(self, session: Session) -> CandidateSnapshot | None:
        """The caller's own snapshot. No other candidate's can be reached from here (3.6)."""
        if session.role is not Role.CANDIDATE:
            raise Forbidden()
        return await self._db.scalar(
            select(CandidateSnapshot)
            .where(CandidateSnapshot.account_identifier == session.account_identifier)
            .order_by(CandidateSnapshot.synced_at.desc())
            .limit(1)
        )

    async def list_self(
        self, *, session: Session, language: Lang = DEFAULT_LANGUAGE
    ) -> list[MatchSelfView] | NotConfirmed:
        """The caller's own scores for the open jobs, best first.

        ``NotConfirmed`` until a CV version is confirmed (1.9). Empty while the
        candidate is Placed or Declined (3.8, amended by public-job-board 3.9).
        """
        candidate = await self._own_snapshot(session)
        if candidate is None or candidate.facts_version_id is None:
            return NotConfirmed()
        if candidate.lifecycle_state not in MATCH_VISIBLE_STATES:
            return []
        rows = await self._db.execute(
            select(MatchResult, JobSnapshot)
            .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
            .where(MatchResult.record_id == candidate.record_id, JobSnapshot.status == OPEN_STATUS)
            .order_by(MatchResult.score.desc(), JobSnapshot.title, JobSnapshot.job_id)
        )
        return [self._self_view(result, job, language) for result, job in rows.all()]

    async def get_self(
        self, *, session: Session, job_id: str, language: Lang = DEFAULT_LANGUAGE
    ) -> MatchSelfView | NotConfirmed:
        """The caller's own score for one job; NotFound when there is none to show.

        A job that is no longer Open still answers with its last result, marked
        Stale (1.10).
        """
        candidate = await self._own_snapshot(session)
        if candidate is None or candidate.facts_version_id is None:
            return NotConfirmed()
        if candidate.lifecycle_state not in MATCH_VISIBLE_STATES:
            raise NotFound()
        row = (
            await self._db.execute(
                select(MatchResult, JobSnapshot)
                .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
                .where(MatchResult.record_id == candidate.record_id, MatchResult.job_id == job_id)
            )
        ).first()
        if row is None:
            raise NotFound()
        result, job = row
        return self._self_view(result, job, language)

    def _self_view(self, result: MatchResult, job: JobSnapshot, language: Lang) -> MatchSelfView:
        return MatchSelfView(
            job=job_summary(job),
            score=result.score,
            band=result.band,
            explanation=self_explanation(result.explanation, language),
            stale=result.stale or job.status != OPEN_STATUS,
            computed_at=result.computed_at,
        )

    # --- HL_Admin reads -------------------------------------------------------------

    @staticmethod
    def _require_admin(session: Session) -> None:
        if not session.is_admin:
            raise Forbidden()

    async def ranking(
        self,
        *,
        session: Session,
        job_id: str,
        band: Band | None = None,
        language: Lang = DEFAULT_LANGUAGE,
    ) -> list[MatchAdminView]:
        """Every rankable candidate for the job, by Band and then by score (4.1).

        Candidates who are Declined or Placed, or have no confirmed facts, are not
        ranked (4.3). ``band`` filters; it never removes a candidate from the pool.
        """
        self._require_admin(session)
        job = await self._db.get(JobSnapshot, job_id)
        if job is None:
            raise NotFound()
        query = (
            select(MatchResult, CandidateSnapshot)
            .join(CandidateSnapshot, CandidateSnapshot.record_id == MatchResult.record_id)
            .where(
                MatchResult.job_id == job_id,
                CandidateSnapshot.eligible.is_(True),
                CandidateSnapshot.lifecycle_state.not_in(NOT_RANKED),
            )
            .order_by(_BAND_ORDER, MatchResult.score.desc(), MatchResult.record_id)
        )
        if band is not None:
            query = query.where(MatchResult.band == band)
        rows = await self._db.execute(query)
        return [
            self._admin_view(result, candidate, language, stale_job=job.status != OPEN_STATUS)
            for result, candidate in rows.all()
        ]

    async def candidate_matches(
        self, *, session: Session, record_id: str, language: Lang = DEFAULT_LANGUAGE
    ) -> list[MatchAdminView]:
        """One candidate's scores for the open jobs, best first, for the admin record page."""
        self._require_admin(session)
        candidate = await self._db.get(CandidateSnapshot, record_id)
        if candidate is None:
            raise NotFound()
        if not candidate.eligible:
            return []
        rows = await self._db.execute(
            select(MatchResult, JobSnapshot)
            .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
            .where(MatchResult.record_id == record_id, JobSnapshot.status == OPEN_STATUS)
            .order_by(_BAND_ORDER, MatchResult.score.desc(), JobSnapshot.job_id)
        )
        return [
            replace(self._admin_view(result, candidate, language), job=job_summary(job))
            for result, job in rows.all()
        ]

    def _admin_view(
        self,
        result: MatchResult,
        candidate: CandidateSnapshot,
        language: Lang,
        *,
        stale_job: bool = False,
    ) -> MatchAdminView:
        return MatchAdminView(
            record_id=candidate.record_id,
            full_name=str((candidate.profile or {}).get("full_name", "")),
            lifecycle_state=candidate.lifecycle_state,
            score=result.score,
            band=result.band,
            explanation=admin_explanation(result.explanation, result.components, language),
            stale=result.stale or stale_job,
            computed_at=result.computed_at,
        )

    async def request_recompute(
        self, *, session: Session, job_id: str, record_id: str | None = None
    ) -> int:
        """Schedule a recompute of one pair, or of a whole job's ranking (4.8).

        The stored results are marked Stale and keep being served until the worker
        replaces them (7.5). Returns how many results were marked.
        """
        self._require_admin(session)
        if await self._db.get(JobSnapshot, job_id) is None:
            raise NotFound()
        condition = [MatchResult.job_id == job_id]
        if record_id is not None:
            condition.append(MatchResult.record_id == record_id)
        result = await self._db.execute(
            update(MatchResult).where(*condition, MatchResult.stale.is_(False)).values(stale=True)
        )
        await self._db.commit()
        if self._tasks is not None:
            kind = MatchTaskKind.PAIR if record_id is not None else MatchTaskKind.JOB_CHANGED
            await self._tasks.enqueue(kind=kind, record_id=record_id, job_id=job_id)
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


def gaps_of(stored: dict[str, Any]) -> Sequence[Gap]:
    """The Gaps of a stored explanation, as the guidance service reads them."""
    return [Gap(item["requirement"], item["severity"]) for item in stored.get("gaps", [])]
