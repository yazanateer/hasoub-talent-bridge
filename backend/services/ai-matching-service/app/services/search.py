"""SearchService: Admin_Search over the confirmed candidate pool (Requirement 5).

Search reads only ``candidate_snapshot`` rows that are ``eligible``: confirmed
facts, not Declined (5.9). A snapshot holds no human-only note, so a query whose
words exist only in such a note finds nothing (6.2).

Three kinds of answer, named in the result's ``intent``:

* ``filter``: Filters only. Every candidate satisfying all of them (5.1).
* ``list``: the question asks for everyone with a skill or in a place. Answered
  exhaustively from the normalised columns, never from a top-K (5.3).
* ``rank``: anything else. Full-text rank and vector similarity each give a
  top-50; reciprocal-rank fusion orders them. A hit is kept only when it matches
  lexically, has one of the skills asked for, or is similar enough to the query;
  otherwise nothing is returned rather than a nearest neighbour (5.7).

When the question names an open job, the order is that job's Suitability_Score
and the Band is shown next to each result (5.4).

The query is data. It is handed to ``parse_query`` as a value and to the full-text
search through ``websearch_to_tsquery``, which accepts any text; it is never
concatenated into SQL or into an instruction (5.8).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import OPEN_STATUS
from app.clients.notes import NotesClient, NotesRead
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.matching_enums import Band
from app.services.errors import Forbidden
from app.services.matching import APPROVED_ACTIVE
from app.services.model_client import JobRef, QueryIntent
from app.services.scorer import EvidenceRef, evidence_by_skill
from app.services.session import Session
from app.services.skills import find_skills, fold, normalize, normalize_location
from app.services.snapshot import SnapshotEmbeddings

RANK_POOL = 50
RRF_K = 60
MAX_MATCHED_FACTS = 5

# Words that carry no search meaning, removed before the full-text search so a
# question's grammar does not match every profile.
_STOPWORDS = frozenset(
    fold(word)
    for word in [
        "a",
        "an",
        "and",
        "are",
        "at",
        "be",
        "best",
        "by",
        "can",
        "candidate",
        "candidates",
        "could",
        "do",
        "does",
        "every",
        "everyone",
        "find",
        "for",
        "from",
        "good",
        "has",
        "have",
        "i",
        "in",
        "is",
        "it",
        "know",
        "knows",
        "list",
        "live",
        "lives",
        "me",
        "of",
        "on",
        "or",
        "people",
        "person",
        "show",
        "that",
        "the",
        "their",
        "to",
        "who",
        "whom",
        "which",
        "with",
        "would",
        "all",
        "any",
        "و",
        "في",
        "من",
        "مع",
        "على",
        "عن",
        "الى",
        "إلى",
        "هو",
        "هي",
        "كل",
        "مين",
        "اللي",
        "الذين",
        "او",
        "أو",
        "يعرف",
        "بيعرف",
        "مرشح",
        "مرشحين",
        "של",
        "עם",
        "את",
        "על",
        "אל",
        "או",
        "כל",
        "מי",
        "אילו",
        "איזה",
        "יודע",
        "יודעת",
        "מועמד",
        "מועמדים",
        "מועמדת",
        "ב",
        "ל",
        "ה",
        "ו",
    ]
)
_TOKEN = re.compile(r"[^\W_]+(?:[.+#/'-][^\W_]+)*[+#]*", re.UNICODE)


class QueryParser(Protocol):
    """The guarded model, as SearchService uses it (``LoggedModelClient``)."""

    async def parse_query(self, *, query: str, jobs: Sequence[JobRef] = ()) -> QueryIntent: ...


@dataclass(frozen=True)
class SearchFilters:
    skills: tuple[str, ...] = ()
    education: str | None = None
    location: str | None = None
    lifecycle_state: str | None = None
    min_years: int | None = None
    available: bool | None = None


@dataclass(frozen=True)
class SearchExplanation:
    matched_filters: list[str] = field(default_factory=list)
    matched_facts: list[EvidenceRef] = field(default_factory=list)
    job_band: Band | None = None


@dataclass(frozen=True)
class SearchHit:
    record_id: str
    full_name: str
    lifecycle_state: str
    rank_score: float
    explanation: SearchExplanation


@dataclass(frozen=True)
class SearchPage:
    items: list[SearchHit]
    total: int
    intent: str
    no_match: bool


def query_tokens(query: str) -> list[str]:
    """The meaningful words of a query, folded, each once, in order."""
    tokens = []
    for match in _TOKEN.finditer(fold(query)):
        token = match.group()
        if len(token) > 1 and token not in _STOPWORDS and token not in tokens:
            tokens.append(token)
    return tokens


def _websearch(tokens: Sequence[str]) -> str:
    """An OR query for ``websearch_to_tsquery``; each token is quoted, so it is only text."""
    return " OR ".join('"' + token.replace('"', " ") + '"' for token in tokens)


def _skill_tokens(skills: Sequence[str]) -> tuple[list[str], list[str]]:
    """Filter skills as (canonical tokens of the vocabulary, other words)."""
    known, other = [], []
    for skill in skills:
        token = normalize(skill)
        if token is not None and token not in known:
            known.append(token)
        elif token is None and (folded := fold(skill)) and folded not in other:
            other.append(folded)
    return known, other


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list | tuple):
        return ", ".join(_text(item) for item in value)
    if isinstance(value, bool) or value is None:
        return ""
    return str(value)


def _fields(candidate: CandidateSnapshot) -> list[EvidenceRef]:
    refs = [
        EvidenceRef("fact", name, text)
        for name in sorted(candidate.facts or {})
        if (text := _text((candidate.facts or {})[name]))
    ]
    refs += [
        EvidenceRef("profile", name, text)
        for name in ("key_skills", "desired_title", "summary", "location")
        if (text := _text((candidate.profile or {}).get(name)))
    ]
    return refs


def _lexical_evidence(candidate: CandidateSnapshot, tokens: Sequence[str]) -> list[EvidenceRef]:
    """Fields of the candidate's own data that contain one of the words, as whole words."""
    if not tokens:
        return []
    alternation = "|".join(re.escape(token) for token in tokens)
    pattern = re.compile(rf"(?<![\w+#])(?:{alternation})(?![\w+#])")
    found = []
    for ref in _fields(candidate):
        if pattern.search(fold(ref.snippet)):
            found.append(EvidenceRef(ref.kind, ref.key, " ".join(ref.snippet.split())[:160]))
    return found


class SearchService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        model: QueryParser,
        embeddings: SnapshotEmbeddings,
        notes: NotesClient,
        min_similarity: float,
        page_size_max: int,
    ) -> None:
        self._db = db
        self._model = model
        self._embeddings = embeddings
        self._notes = notes
        self._min_similarity = min_similarity
        self._page_size_max = page_size_max

    async def search(
        self,
        *,
        session: Session,
        filters: SearchFilters | None = None,
        query: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> SearchPage:
        """Candidates matching the Filters and the query, with why each one matched.

        HL_Admin only (5.10). ``total`` counts every match; ``items`` is one page.
        """
        if not session.is_admin:
            raise Forbidden()
        filters = filters or SearchFilters()
        conditions, labels, filter_skills = self._filter_conditions(filters)
        text = " ".join((query or "").split())

        if not text:
            ranked = await self._all(conditions)
            intent_kind, intent, tokens, job = "filter", None, [], None
        else:
            jobs = await self._open_jobs()
            intent = await self._model.parse_query(
                query=text, jobs=[JobRef(job_id, title) for job_id, title in jobs]
            )
            tokens = query_tokens(text)
            if intent.locations:
                conditions.append(CandidateSnapshot.location_norm.in_(intent.locations))
            job = intent.job_id
            if intent.kind == "list":
                intent_kind = "list"
                if intent.skills:
                    conditions.append(CandidateSnapshot.skills.contains(list(intent.skills)))
                ranked = (
                    await self._by_job(conditions, job, require_result=False)
                    if job
                    else await self._all(conditions)
                )
            else:
                intent_kind = "rank"
                ranked = (
                    await self._by_job(conditions, job, require_result=True)
                    if job
                    else await self._ranked(conditions, text, tokens, intent)
                )

        size = max(1, min(page_size, self._page_size_max))
        start = (max(page, 1) - 1) * size
        skills = [*filter_skills, *(intent.skills if intent else ())]
        items = [
            await self._hit(candidate, score, band, labels, intent, skills, tokens)
            for candidate, score, band in ranked[start : start + size]
        ]
        return SearchPage(items=items, total=len(ranked), intent=intent_kind, no_match=not ranked)

    # --- conditions -------------------------------------------------------------

    def _filter_conditions(
        self, filters: SearchFilters
    ) -> tuple[list[ColumnElement[bool]], list[str], list[str]]:
        # Only candidates with confirmed facts who are not Declined (5.9).
        conditions: list[ColumnElement[bool]] = [CandidateSnapshot.eligible.is_(True)]
        labels: list[str] = []
        known, other = _skill_tokens(filters.skills)
        if known:
            conditions.append(CandidateSnapshot.skills.contains(known))
        for word in other:
            conditions.append(self._has_words([word]))
        labels += [f"skills: {token}" for token in (*known, *other)]
        if filters.education and (words := query_tokens(filters.education)):
            for word in words:
                conditions.append(self._has_words([word]))
            labels.append(f"education: {filters.education.strip()}")
        if filters.location and filters.location.strip():
            city = normalize_location(filters.location)
            if city is not None:
                conditions.append(CandidateSnapshot.location_norm == city)
            else:
                conditions.append(
                    func.lower(CandidateSnapshot.profile["location"].astext).contains(
                        filters.location.strip().lower(), autoescape=True
                    )
                )
            labels.append(f"location: {city or filters.location.strip()}")
        if filters.lifecycle_state:
            conditions.append(CandidateSnapshot.lifecycle_state == filters.lifecycle_state)
            labels.append(f"lifecycle_state: {filters.lifecycle_state}")
        if filters.min_years is not None:
            conditions.append(CandidateSnapshot.years_experience >= filters.min_years)
            labels.append(f"min_years: {filters.min_years}")
        if filters.available is not None:
            active = CandidateSnapshot.lifecycle_state == APPROVED_ACTIVE
            conditions.append(active if filters.available else ~active)
            labels.append(f"available: {'yes' if filters.available else 'no'}")
        return conditions, labels, [*known, *other]

    @staticmethod
    def _has_words(tokens: Sequence[str]) -> ColumnElement[bool]:
        return CandidateSnapshot.search_tsv.op("@@")(
            func.websearch_to_tsquery("simple", _websearch(tokens))
        )

    async def _open_jobs(self) -> list[tuple[str, str]]:
        rows = await self._db.execute(
            select(JobSnapshot.job_id, JobSnapshot.title)
            .where(JobSnapshot.status == OPEN_STATUS)
            .order_by(func.length(JobSnapshot.title).desc(), JobSnapshot.job_id)
        )
        return [(job_id, title) for job_id, title in rows.all()]

    # --- result sets: (snapshot, rank score, job band) --------------------------

    async def _all(
        self, conditions: Sequence[ColumnElement[bool]]
    ) -> list[tuple[CandidateSnapshot, float, Band | None]]:
        rows = await self._db.scalars(
            select(CandidateSnapshot)
            .where(*conditions)
            .order_by(CandidateSnapshot.profile["full_name"].astext, CandidateSnapshot.record_id)
        )
        return [(candidate, 1.0, None) for candidate in rows.all()]

    async def _by_job(
        self, conditions: Sequence[ColumnElement[bool]], job_id: str, *, require_result: bool
    ) -> list[tuple[CandidateSnapshot, float, Band | None]]:
        """Ordered by the job's Suitability_Score. A list question keeps candidates
        that have no result yet, after the scored ones."""
        on = (MatchResult.record_id == CandidateSnapshot.record_id) & (MatchResult.job_id == job_id)
        rows = await self._db.execute(
            select(CandidateSnapshot, MatchResult.score, MatchResult.band)
            .join(MatchResult, on, isouter=not require_result)
            .where(*conditions)
            .order_by(MatchResult.score.desc().nulls_last(), CandidateSnapshot.record_id)
        )
        return [(candidate, (score or 0) / 100, band) for candidate, score, band in rows.all()]

    async def _ranked(
        self,
        conditions: Sequence[ColumnElement[bool]],
        text: str,
        tokens: Sequence[str],
        intent: QueryIntent,
    ) -> list[tuple[CandidateSnapshot, float, Band | None]]:
        lexical: list[str] = []
        if tokens:
            tsquery = func.websearch_to_tsquery("simple", _websearch(tokens))
            rows = await self._db.execute(
                select(CandidateSnapshot.record_id)
                .where(*conditions, CandidateSnapshot.search_tsv.op("@@")(tsquery))
                .order_by(
                    func.ts_rank(CandidateSnapshot.search_tsv, tsquery).desc(),
                    CandidateSnapshot.record_id,
                )
                .limit(RANK_POOL)
            )
            lexical = [record_id for (record_id,) in rows.all()]

        [vector] = await self._embeddings.embed([text], query=text)
        distance = CandidateSnapshot.embedding.cosine_distance(vector)
        nearest = await self._db.execute(
            select(CandidateSnapshot.record_id, distance)
            .where(*conditions)
            .order_by(distance, CandidateSnapshot.record_id)
            .limit(RANK_POOL)
        )
        similar = [(record_id, 1.0 - float(dist)) for record_id, dist in nearest.all()]

        scores: dict[str, float] = {}
        for position, record_id in enumerate(lexical, 1):
            scores[record_id] = scores.get(record_id, 0.0) + 1.0 / (RRF_K + position)
        for position, pair in enumerate(similar, 1):
            scores[pair[0]] = scores.get(pair[0], 0.0) + 1.0 / (RRF_K + position)
        if not scores:
            return []

        candidates = (
            await self._db.scalars(
                select(CandidateSnapshot).where(CandidateSnapshot.record_id.in_(scores))
            )
        ).all()
        similarity = dict(similar)
        wanted = set(intent.skills)
        best = 2.0 / (RRF_K + 1)
        kept: list[tuple[CandidateSnapshot, float, Band | None]] = [
            (candidate, scores[candidate.record_id] / best, None)
            for candidate in candidates
            # 5.7: a hit needs a lexical match, a skill that was asked for, or
            # enough similarity. Being the nearest of a bad lot is not a match.
            if candidate.record_id in lexical
            or wanted & set(candidate.skills or [])
            or similarity.get(candidate.record_id, 0.0) >= self._min_similarity
        ]
        kept.sort(key=lambda item: (-item[1], item[0].record_id))
        return kept

    # --- explanation ------------------------------------------------------------

    async def _hit(
        self,
        candidate: CandidateSnapshot,
        rank_score: float,
        band: Band | None,
        labels: Sequence[str],
        intent: QueryIntent | None,
        skills: Sequence[str],
        tokens: Sequence[str],
    ) -> SearchHit:
        facts: list[EvidenceRef] = []
        own = evidence_by_skill(candidate, NotesRead(record_id=candidate.record_id))
        missing = []
        for skill in dict.fromkeys(skills):
            if skill in own:
                facts.append(own[skill][1])
            elif skill in (candidate.skills or []):
                missing.append(skill)
        if missing:
            # The skill is in the snapshot but not in the candidate's own data: it
            # came from an AI-usable note. Search is HL_Admin-only, so cite it (6.3).
            notes = await self._notes.ai_usable_notes(candidate.record_id)
            for note in notes.notes:
                for item in find_skills({}, note.text):
                    if item.skill in missing:
                        facts.append(EvidenceRef("note", note.note_id, item.snippet))
                        missing.remove(item.skill)
        if intent is not None and intent.locations and candidate.location_norm:
            location = _text((candidate.profile or {}).get("location"))
            facts.append(EvidenceRef("profile", "location", location))
        seen = {(ref.kind, ref.key) for ref in facts}
        for ref in _lexical_evidence(candidate, tokens):
            if (ref.kind, ref.key) not in seen:
                facts.append(ref)
                seen.add((ref.kind, ref.key))
        matched = list(labels)
        if intent is not None:
            matched += [f"skills: {skill}" for skill in intent.skills if skill in candidate.skills]
            matched += [f"location: {candidate.location_norm}"] if intent.locations else []
        return SearchHit(
            record_id=candidate.record_id,
            full_name=_text((candidate.profile or {}).get("full_name")),
            lifecycle_state=candidate.lifecycle_state,
            rank_score=round(min(max(rank_score, 0.0), 1.0), 4),
            explanation=SearchExplanation(
                matched_filters=list(dict.fromkeys(matched)),
                matched_facts=facts[:MAX_MATCHED_FACTS],
                job_band=band,
            ),
        )
