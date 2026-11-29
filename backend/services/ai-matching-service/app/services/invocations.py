"""Model invocation log and the guarded entry point to the model (8.4, 6.6).

``LoggedModelClient`` and ``LoggedEmbeddingClient`` are the only way matching code
calls a model. They do three things the raw clients do not:

* record every call: its purpose, identifiers of its input, its duration and its
  outcome. Never a name, CV text, note text or query text: ``input_ids`` accepts
  only a fixed set of identifier keys, and a query is recorded as a hash;
* ground every wording before returning it, so an ungrounded draft cannot be
  stored by forgetting a step;
* refuse an input that could carry a note from outside the AI_Notes_Contract.
  Notes are accepted only as the ``NotesRead`` the NotesClient produces, and a
  breakdown may cite only notes of that ``NotesRead``. Guidance is
  Candidate-facing and may cite no note at all. A refused call raises
  ``RejectedModelInput`` and is recorded with the outcome ``rejected_input``.
"""

import asyncio
import hashlib
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.notes import NotesRead
from app.models.model_invocation import ModelInvocation
from app.services.assistant.topics import Topic
from app.services.embeddings import EmbeddingClient
from app.services.grounding import (
    Explanation,
    GroundedAnswer,
    GuidanceItem,
    ground_answer,
    ground_explanation,
    ground_guidance,
)
from app.services.model_client import (
    AnswerFact,
    AnswerHelp,
    JobRef,
    Lang,
    ModelClient,
    ProfileFacts,
    QueryIntent,
    RouteDraft,
    StubModelClient,
)
from app.services.scorer import Gap, ScoreBreakdown
from app.services.session import Role

logger = logging.getLogger(__name__)

# The only keys an invocation row may carry: identifiers, never content.
INPUT_ID_KEYS = frozenset(
    {"record_id", "job_id", "query_hash", "language", "count", "role", "topics"}
)
_MAX_ID_LENGTH = 64

OUTCOME_OK = "ok"
OUTCOME_ERROR = "error"
OUTCOME_REJECTED = "rejected_input"

# Words a reason when every sentence a model proposed was dropped.
_FALLBACK = StubModelClient()


class RejectedModelInput(Exception):
    """An input that could carry data from outside the allowed sources was refused."""


class InvocationSink(Protocol):
    async def record(
        self, *, purpose: str, input_ids: Mapping[str, str | int], duration_ms: int, outcome: str
    ) -> None: ...


def query_hash(query: str) -> str:
    """A stable identifier of a query's text that does not reveal it."""
    return hashlib.sha256(" ".join(query.split()).casefold().encode("utf-8")).hexdigest()[:32]


def checked_input_ids(input_ids: Mapping[str, str | int | None]) -> dict[str, str | int]:
    """Only known identifier keys with short values; anything else is a programming error."""
    checked: dict[str, str | int] = {}
    for key, value in input_ids.items():
        if value is None:
            continue
        if key not in INPUT_ID_KEYS:
            raise ValueError(f"{key!r} is not an invocation identifier")
        if isinstance(value, bool) or not isinstance(value, str | int):
            raise ValueError(f"the value of {key!r} is not an identifier")
        if isinstance(value, str) and (
            len(value) > _MAX_ID_LENGTH or any(c.isspace() for c in value)
        ):
            raise ValueError(f"the value of {key!r} is not an identifier")
        checked[key] = value
    return checked


class SqlInvocationSink:
    """Writes ``ModelInvocation`` rows. A failure to log is logged, never raised."""

    def __init__(
        self,
        sessions: Callable[[], AbstractAsyncContextManager[AsyncSession]],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._clock = clock

    async def record(
        self, *, purpose: str, input_ids: Mapping[str, str | int], duration_ms: int, outcome: str
    ) -> None:
        try:
            async with self._sessions() as db:
                db.add(
                    ModelInvocation(
                        purpose=purpose,
                        input_ids=dict(input_ids),
                        duration_ms=duration_ms,
                        outcome=outcome,
                        created_at=self._clock(),
                    )
                )
                await db.commit()
        except Exception:
            logger.exception("model invocation %s could not be recorded", purpose)


class _Logged:
    def __init__(
        self, sink: InvocationSink, timer: Callable[[], float] = time.perf_counter
    ) -> None:
        self._sink = sink
        self._timer = timer

    async def _record(
        self, purpose: str, ids: Mapping[str, str | int | None], started: float, outcome: str
    ) -> None:
        duration_ms = max(0, int((self._timer() - started) * 1000))
        await self._sink.record(
            purpose=purpose,
            input_ids=checked_input_ids(ids),
            duration_ms=duration_ms,
            outcome=outcome,
        )

    async def _reject(
        self, purpose: str, ids: Mapping[str, str | int | None], reason: str
    ) -> RejectedModelInput:
        await self._record(purpose, ids, self._timer(), OUTCOME_REJECTED)
        logger.warning("model input rejected for %s: %s", purpose, reason)
        return RejectedModelInput(reason)


class LoggedModelClient(_Logged):
    """The model as matching code may use it: guarded, grounded and recorded."""

    def __init__(
        self,
        model: ModelClient,
        sink: InvocationSink,
        timer: Callable[[], float] = time.perf_counter,
    ) -> None:
        super().__init__(sink, timer)
        self._model = model

    async def explain(
        self,
        *,
        breakdown: ScoreBreakdown,
        notes: NotesRead,
        language: Lang,
        record_id: str,
        job_id: str,
    ) -> Explanation:
        ids: dict[str, str | int | None] = {
            "record_id": record_id,
            "job_id": job_id,
            "language": language,
        }
        # isinstance is checked at run time on purpose: a caller that bypasses the
        # type checker must still not get a raw note into a model input (6.6).
        if not isinstance(notes, NotesRead):
            raise await self._reject(
                "explain", ids, "notes must be the NotesRead of the NotesClient"
            )
        if notes.record_id != record_id:
            raise await self._reject("explain", ids, "the notes belong to another candidate")
        known = {note.note_id for note in notes.notes}
        refs = [item.evidence for item in breakdown.strengths]
        refs += [item.evidence for item in breakdown.uncertainties]
        cited = [ref.key for ref in refs if ref.kind == "note"]
        if any(key not in known for key in cited):
            raise await self._reject("explain", ids, "the breakdown cites a note that was not read")

        started = self._timer()
        try:
            draft = await self._model.explain(breakdown=breakdown, language=language)
        except Exception:
            await self._record("explain", ids, started, OUTCOME_ERROR)
            raise
        fallback = (await _FALLBACK.explain(breakdown=breakdown, language=language)).reason
        explanation = ground_explanation(draft, breakdown, fallback_reason=fallback)
        outcome = f"grounded_dropped:{explanation.dropped}" if explanation.dropped else OUTCOME_OK
        await self._record("explain", ids, started, outcome)
        return explanation

    async def guide(
        self,
        *,
        profile: ProfileFacts,
        gaps: Sequence[Gap],
        language: Lang,
        record_id: str,
        job_id: str | None,
    ) -> list[GuidanceItem]:
        ids: dict[str, str | int | None] = {
            "record_id": record_id,
            "job_id": job_id,
            "language": language,
        }
        if not isinstance(profile, ProfileFacts):
            raise await self._reject("guide", ids, "the profile must be ProfileFacts")
        refs = [*profile.evidence, *(listed.evidence for listed in profile.listed_only)]
        if any(ref.kind == "note" for ref in refs):
            raise await self._reject("guide", ids, "guidance may not use notes")

        started = self._timer()
        try:
            drafts = await self._model.guide(profile=profile, gaps=gaps, language=language)
        except Exception:
            await self._record("guide", ids, started, OUTCOME_ERROR)
            raise
        items = ground_guidance(drafts, profile, gaps)
        dropped = len(drafts) - len(items)
        outcome = f"grounded_dropped:{dropped}" if dropped else OUTCOME_OK
        await self._record("guide", ids, started, outcome)
        return items

    async def parse_query(self, *, query: str, jobs: Sequence[JobRef] = ()) -> QueryIntent:
        ids: dict[str, str | int | None] = {"query_hash": query_hash(query)}
        started = self._timer()
        try:
            intent = await self._model.parse_query(query=query, jobs=jobs)
        except Exception:
            await self._record("parse_query", ids, started, OUTCOME_ERROR)
            raise
        known_jobs = {job.job_id for job in jobs}
        if intent.job_id is not None and intent.job_id not in known_jobs:
            # A job the caller did not offer is an invention; drop it (2.2).
            intent = QueryIntent(
                kind=intent.kind, skills=intent.skills, locations=intent.locations, text=intent.text
            )
            await self._record("parse_query", ids, started, "grounded_dropped:1")
            return intent
        await self._record("parse_query", ids, started, OUTCOME_OK)
        return intent

    # --- the Assistant (ai-help-assistant 6.4) -----------------------------------------
    # The Question, the Facts and the Answer are never recorded: only the Role, the
    # language, the Topics and how many Facts there were, plus the one record or job
    # an Answer is about when there is exactly one.

    async def route_question(
        self,
        *,
        question: str,
        role: Role,
        topics: Sequence[Topic],
        language: Lang,
        timeout_seconds: float,
    ) -> RouteDraft:
        ids: dict[str, str | int | None] = {"role": role.value, "language": language}
        started = self._timer()
        try:
            draft = await asyncio.wait_for(
                self._model.route_question(
                    question=question, role=role, topics=topics, language=language
                ),
                timeout=timeout_seconds,
            )
        except Exception:
            await self._record("assistant_route", ids, started, OUTCOME_ERROR)
            raise
        await self._record("assistant_route", ids, started, OUTCOME_OK)
        return draft

    async def answer(
        self,
        *,
        question: str,
        language: Lang,
        facts: Sequence[AnswerFact],
        help: Sequence[AnswerHelp],
        dont_know: AnswerHelp,
        fallback_route: str | None,
        timeout_seconds: float,
        role: Role,
        topics: Sequence[Topic],
        record_ids: Sequence[str] = (),
        job_ids: Sequence[str] = (),
    ) -> GroundedAnswer:
        """The model's Answer, grounded before it is returned (3.1 to 3.5)."""
        ids: dict[str, str | int | None] = {
            "role": role.value,
            "language": language,
            "topics": ",".join(topic.value for topic in topics) or None,
            "count": len(facts),
            "record_id": record_ids[0] if len(record_ids) == 1 else None,
            "job_id": job_ids[0] if len(job_ids) == 1 else None,
        }
        started = self._timer()
        try:
            draft = await asyncio.wait_for(
                self._model.answer(question=question, language=language, facts=facts, help=help),
                timeout=timeout_seconds,
            )
        except Exception:
            await self._record("assistant_answer", ids, started, OUTCOME_ERROR)
            raise
        grounded = ground_answer(
            draft,
            facts=facts,
            help=help,
            language=language,
            dont_know=dont_know,
            fallback_route=fallback_route,
        )
        outcome = f"grounded_dropped:{grounded.dropped}" if grounded.dropped else OUTCOME_OK
        await self._record("assistant_answer", ids, started, outcome)
        return grounded


class LoggedEmbeddingClient(_Logged):
    """The embedding client with every call recorded by identifiers and count."""

    def __init__(
        self,
        embeddings: EmbeddingClient,
        sink: InvocationSink,
        timer: Callable[[], float] = time.perf_counter,
    ) -> None:
        super().__init__(sink, timer)
        self._embeddings = embeddings

    async def embed(
        self,
        texts: list[str],
        *,
        record_id: str | None = None,
        job_id: str | None = None,
        query: str | None = None,
    ) -> list[list[float]]:
        ids: dict[str, Any] = {
            "record_id": record_id,
            "job_id": job_id,
            "query_hash": query_hash(query) if query is not None else None,
            "count": len(texts),
        }
        started = self._timer()
        try:
            # A search question is embedded as a query, everything else as a document.
            vectors = await self._embeddings.embed(
                texts, purpose="query" if query is not None else "document"
            )
        except Exception:
            await self._record("embed", ids, started, OUTCOME_ERROR)
            raise
        await self._record("embed", ids, started, OUTCOME_OK)
        return vectors
