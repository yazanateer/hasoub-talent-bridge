"""The guarded, logged model wrapper and the invocation log (task 8.3; 8.4, 6.6)."""

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.notes import AiUsableNote, NotesRead
from app.models import Band, ModelInvocation
from app.services.embeddings import LocalEmbeddingClient
from app.services.grounding import Explanation
from app.services.invocations import (
    INPUT_ID_KEYS,
    LoggedEmbeddingClient,
    LoggedModelClient,
    RejectedModelInput,
    SqlInvocationSink,
    checked_input_ids,
    query_hash,
)
from app.services.model_client import (
    DraftItem,
    ExplanationDraft,
    ExtractedFieldDraft,
    GuidanceDraft,
    JobRef,
    Lang,
    ListedSkill,
    ProfileFacts,
    QueryIntent,
    StubModelClient,
)
from app.services.scorer import EvidenceRef, Gap, ScoreBreakdown, Strength, Uncertainty
from tests.conftest import requires_db
from tests.fakes import sessions_for

NOW = datetime(2026, 11, 13, tzinfo=UTC)
RECORD = "rec-1"
JOB = "job-1"
PERSONAL = "Dana Levi built the Haifa clinic booking system in SQL"
NOTE_TEXT = "Dana was calm and precise in the interview; strong in Kubernetes."

SQL = Strength("sql", EvidenceRef("fact", "experience_1", PERSONAL))
PYTHON = Uncertainty("python", EvidenceRef("fact", "skill_1", "Python"))
NOTED = Strength("kubernetes", EvidenceRef("note", "note-1", NOTE_TEXT))
DOCKER = Gap("docker", "required")
NOTES = NotesRead(
    record_id=RECORD,
    notes=(AiUsableNote(note_id="note-1", text=NOTE_TEXT, updated_at=NOW),),
    fingerprint="f" * 64,
)
NO_NOTES = NotesRead(record_id=RECORD)


def _breakdown(*strengths: Strength) -> ScoreBreakdown:
    return ScoreBreakdown(
        score=58,
        band=Band.POSSIBLE_FIT,
        strengths=strengths or (SQL,),
        gaps=(DOCKER,),
        uncertainties=(PYTHON,),
        components={"required": 37.0, "nice_to_have": 15.0, "semantic": 1.0, "evidence": 5.0},
    )


class MemorySink:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    async def record(
        self, *, purpose: str, input_ids: Mapping[str, str | int], duration_ms: int, outcome: str
    ) -> None:
        self.rows.append(
            {
                "purpose": purpose,
                "input_ids": dict(input_ids),
                "duration_ms": duration_ms,
                "outcome": outcome,
            }
        )


class Ticker:
    """A timer that advances 0.25 s on every reading."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 0.25
        return self.now


class ScriptedModel:
    """A model that returns whatever it is given, and records what it was asked."""

    def __init__(
        self,
        explanation: ExplanationDraft | None = None,
        guidance: Sequence[GuidanceDraft] = (),
        intent: QueryIntent | None = None,
        error: Exception | None = None,
    ) -> None:
        self._explanation = explanation
        self._guidance = list(guidance)
        self._intent = intent
        self._error = error
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]:
        return []

    async def explain(self, *, breakdown: ScoreBreakdown, language: Lang) -> ExplanationDraft:
        self.calls.append(("explain", {"breakdown": breakdown, "language": language}))
        if self._error:
            raise self._error
        assert self._explanation is not None
        return self._explanation

    async def guide(
        self, *, profile: ProfileFacts, gaps: Sequence[Gap], language: Lang
    ) -> list[GuidanceDraft]:
        self.calls.append(("guide", {"profile": profile, "gaps": list(gaps)}))
        if self._error:
            raise self._error
        return self._guidance

    async def parse_query(self, *, query: str, jobs: Sequence[JobRef] = ()) -> QueryIntent:
        self.calls.append(("parse_query", {"query": query}))
        if self._error:
            raise self._error
        assert self._intent is not None
        return self._intent


def _logged(model: Any = None) -> tuple[LoggedModelClient, MemorySink]:
    sink = MemorySink()
    return LoggedModelClient(model or StubModelClient(), sink, Ticker()), sink


# --- explain ---------------------------------------------------------------------


async def test_explain_returns_a_grounded_explanation_and_records_the_call() -> None:
    logged, sink = _logged()

    explanation = await logged.explain(
        breakdown=_breakdown(), notes=NO_NOTES, language="en", record_id=RECORD, job_id=JOB
    )

    assert isinstance(explanation, Explanation)
    assert explanation.strengths == (SQL,) and explanation.gaps == (DOCKER,)
    assert sink.rows == [
        {
            "purpose": "explain",
            "input_ids": {"record_id": RECORD, "job_id": JOB, "language": "en"},
            "duration_ms": 250,
            "outcome": "ok",
        }
    ]


async def test_explain_records_how_many_items_grounding_dropped() -> None:
    draft = ExplanationDraft(
        reason="Shows sql. Also worked at Google for 9 years.",
        strengths=(DraftItem("sql", "experience_1"), DraftItem("rust", "skill_9")),
    )
    logged, sink = _logged(ScriptedModel(explanation=draft))

    explanation = await logged.explain(
        breakdown=_breakdown(), notes=NO_NOTES, language="en", record_id=RECORD, job_id=JOB
    )

    assert explanation.reason == "Shows sql."
    assert explanation.dropped == 2
    assert sink.rows[0]["outcome"] == "grounded_dropped:2"


async def test_explain_falls_back_to_the_template_reason_when_nothing_survives() -> None:
    logged, _ = _logged(ScriptedModel(explanation=ExplanationDraft(reason="Worked at Google.")))

    explanation = await logged.explain(
        breakdown=_breakdown(), notes=NO_NOTES, language="he", record_id=RECORD, job_id=JOB
    )

    assert explanation.reason.startswith("התאמה אפשרית")


async def test_explain_accepts_a_breakdown_that_cites_a_note_which_was_read() -> None:
    logged, sink = _logged()

    explanation = await logged.explain(
        breakdown=_breakdown(SQL, NOTED), notes=NOTES, language="en", record_id=RECORD, job_id=JOB
    )

    assert NOTED in explanation.strengths
    assert sink.rows[0]["outcome"] == "ok"


@pytest.mark.parametrize(
    "notes",
    [
        NOTE_TEXT,  # raw note text
        [NOTE_TEXT],
        {"record_id": RECORD, "notes": [NOTE_TEXT]},
        None,
        ("human-only note text",),
    ],
)
async def test_notes_that_are_not_a_notes_read_are_rejected_and_recorded(notes: Any) -> None:
    """6.6: only what the NotesClient produced may accompany a model input."""
    model = ScriptedModel(explanation=ExplanationDraft(reason="x"))
    logged, sink = _logged(model)

    with pytest.raises(RejectedModelInput):
        await logged.explain(
            breakdown=_breakdown(), notes=notes, language="en", record_id=RECORD, job_id=JOB
        )

    assert model.calls == []  # the model was never reached
    [row] = sink.rows
    assert row["purpose"] == "explain" and row["outcome"] == "rejected_input"
    assert NOTE_TEXT not in json.dumps(row)


async def test_a_breakdown_citing_a_note_that_was_not_read_is_rejected() -> None:
    model = ScriptedModel(explanation=ExplanationDraft(reason="x"))
    logged, sink = _logged(model)
    smuggled = Strength("kubernetes", EvidenceRef("note", "note-99", "from a human-only note"))

    with pytest.raises(RejectedModelInput, match="was not read"):
        await logged.explain(
            breakdown=_breakdown(smuggled), notes=NOTES, language="en", record_id=RECORD, job_id=JOB
        )

    assert model.calls == [] and sink.rows[0]["outcome"] == "rejected_input"


async def test_notes_of_another_candidate_are_rejected() -> None:
    logged, sink = _logged()

    with pytest.raises(RejectedModelInput, match="another candidate"):
        await logged.explain(
            breakdown=_breakdown(),
            notes=NotesRead(record_id="rec-2"),
            language="en",
            record_id=RECORD,
            job_id=JOB,
        )

    assert sink.rows[0]["outcome"] == "rejected_input"


async def test_a_model_error_is_recorded_and_raised() -> None:
    logged, sink = _logged(ScriptedModel(error=RuntimeError("provider down")))

    with pytest.raises(RuntimeError, match="provider down"):
        await logged.explain(
            breakdown=_breakdown(), notes=NO_NOTES, language="en", record_id=RECORD, job_id=JOB
        )

    assert [row["outcome"] for row in sink.rows] == ["error"]


# --- guide -----------------------------------------------------------------------

LISTED = EvidenceRef("fact", "skill_1", "Python")
PROFILE = ProfileFacts(
    evidence=(LISTED,), listed_only=(ListedSkill("python", LISTED),), missing_sections=("summary",)
)


async def test_guide_returns_grounded_tips_and_records_the_call() -> None:
    logged, sink = _logged()

    items = await logged.guide(
        profile=PROFILE, gaps=[DOCKER], language="ar", record_id=RECORD, job_id=None
    )

    assert [item.kind for item in items] == ["gap_required", "add_context", "add_section"]
    assert sink.rows == [
        {
            "purpose": "guide",
            "input_ids": {"record_id": RECORD, "language": "ar"},
            "duration_ms": 250,
            "outcome": "ok",
        }
    ]


async def test_guide_drops_ungrounded_tips_and_says_so() -> None:
    drafts = [
        GuidanceDraft(1, "gap_required", "Show docker", "It is required.", gap="docker"),
        GuidanceDraft(2, "gap_required", "Learn Kubernetes", "Everyone uses it.", gap="kubernetes"),
    ]
    logged, sink = _logged(ScriptedModel(guidance=drafts))

    items = await logged.guide(
        profile=PROFILE, gaps=[DOCKER], language="en", record_id=RECORD, job_id=JOB
    )

    assert [item.gap for item in items] == ["docker"]
    assert sink.rows[0]["outcome"] == "grounded_dropped:1"


async def test_guidance_may_not_use_notes() -> None:
    """3.7, 6.3: CV_Guidance is Candidate-facing; an admin note never is."""
    model = ScriptedModel()
    logged, sink = _logged(model)
    with_note = ProfileFacts(evidence=(LISTED, EvidenceRef("note", "note-1", NOTE_TEXT)))

    with pytest.raises(RejectedModelInput, match="may not use notes"):
        await logged.guide(
            profile=with_note, gaps=[DOCKER], language="en", record_id=RECORD, job_id=JOB
        )

    assert model.calls == [] and sink.rows[0]["outcome"] == "rejected_input"


async def test_guide_rejects_anything_that_is_not_profile_facts() -> None:
    logged, sink = _logged()

    with pytest.raises(RejectedModelInput):
        await logged.guide(
            profile={"notes": NOTE_TEXT},  # type: ignore[arg-type]
            gaps=[DOCKER],
            language="en",
            record_id=RECORD,
            job_id=JOB,
        )

    assert sink.rows[0]["outcome"] == "rejected_input"


# --- parse_query ------------------------------------------------------------------


async def test_parse_query_records_a_hash_and_never_the_text() -> None:
    logged, sink = _logged()
    query = "who in Haifa knows Kubernetes? ask Dana Levi"

    intent = await logged.parse_query(query=query)

    assert intent.kind == "list" and intent.skills == ("kubernetes",)
    [row] = sink.rows
    assert row["purpose"] == "parse_query" and row["outcome"] == "ok"
    assert row["input_ids"] == {"query_hash": query_hash(query)}
    assert "Haifa" not in json.dumps(row) and "Dana" not in json.dumps(row)


async def test_a_job_the_caller_did_not_offer_is_dropped_from_the_intent() -> None:
    invented = QueryIntent(kind="rank", job_id="job-that-does-not-exist", text="q")
    logged, sink = _logged(ScriptedModel(intent=invented))

    intent = await logged.parse_query(query="q", jobs=[JobRef("job-1", "Backend")])

    assert intent.job_id is None and intent.kind == "rank"
    assert sink.rows[0]["outcome"] == "grounded_dropped:1"


# --- embeddings -------------------------------------------------------------------


async def test_embed_records_identifiers_and_a_count_only() -> None:
    sink = MemorySink()
    logged = LoggedEmbeddingClient(LocalEmbeddingClient(16), sink, Ticker())

    vectors = await logged.embed([PERSONAL, "second text"], record_id=RECORD)

    assert len(vectors) == 2 and len(vectors[0]) == 16
    assert sink.rows == [
        {
            "purpose": "embed",
            "input_ids": {"record_id": RECORD, "count": 2},
            "duration_ms": 250,
            "outcome": "ok",
        }
    ]


async def test_embedding_a_query_records_its_hash() -> None:
    sink = MemorySink()
    logged = LoggedEmbeddingClient(LocalEmbeddingClient(16), sink)

    await logged.embed(["backend developer in Nazareth"], query="backend developer in Nazareth")

    assert sink.rows[0]["input_ids"] == {
        "query_hash": query_hash("backend developer in Nazareth"),
        "count": 1,
    }


async def test_an_embedding_error_is_recorded_and_raised() -> None:
    class Broken:
        async def embed(self, texts: list[str], *, purpose: str = "document") -> list[list[float]]:
            raise RuntimeError("provider down")

    sink = MemorySink()

    with pytest.raises(RuntimeError):
        await LoggedEmbeddingClient(Broken(), sink).embed(["x"], job_id=JOB)

    assert sink.rows[0]["outcome"] == "error" and sink.rows[0]["input_ids"]["job_id"] == JOB


# --- no personal data -------------------------------------------------------------


async def test_the_log_of_a_full_run_holds_no_personal_data() -> None:
    """8.4: identifiers, durations and outcomes; no name, CV text, note or query text."""
    sink = MemorySink()
    model = LoggedModelClient(StubModelClient(), sink)
    embeddings = LoggedEmbeddingClient(LocalEmbeddingClient(16), sink)

    await embeddings.embed([PERSONAL], record_id=RECORD)
    await model.explain(
        breakdown=_breakdown(SQL, NOTED), notes=NOTES, language="en", record_id=RECORD, job_id=JOB
    )
    await model.guide(profile=PROFILE, gaps=[DOCKER], language="en", record_id=RECORD, job_id=JOB)
    await model.parse_query(query="who knows SQL like Dana Levi in Haifa")

    logged = json.dumps(sink.rows)
    for secret in ("Dana", "Levi", "Haifa", "clinic", "calm and precise", "Python", "interview"):
        assert secret not in logged, secret
    assert {key for row in sink.rows for key in row["input_ids"]} <= INPUT_ID_KEYS
    assert [row["purpose"] for row in sink.rows] == ["embed", "explain", "guide", "parse_query"]


@pytest.mark.parametrize(
    "input_ids",
    [
        {"full_name": "Dana Levi"},
        {"query": "who knows SQL"},
        {"record_id": "Dana Levi"},  # whitespace: not an identifier
        {"record_id": "x" * 65},
        {"count": True},
        {"job_id": ["a"]},
    ],
)
def test_only_known_identifier_keys_with_identifier_values_can_be_recorded(
    input_ids: dict[str, Any],
) -> None:
    with pytest.raises(ValueError, match="identifier"):
        checked_input_ids(input_ids)


def test_identifier_check_drops_absent_values_and_keeps_the_rest() -> None:
    assert checked_input_ids({"record_id": RECORD, "job_id": None, "count": 3}) == {
        "record_id": RECORD,
        "count": 3,
    }


def test_query_hash_is_stable_short_and_does_not_reveal_the_query() -> None:
    digest = query_hash("  Who knows   SQL in Haifa? ")

    assert digest == query_hash("who knows sql in haifa?")
    assert digest != query_hash("who knows sql in nazareth?")
    assert len(digest) == 32 and all(char in "0123456789abcdef" for char in digest)
    assert "haifa" not in digest


# --- the SQL sink -----------------------------------------------------------------


class _FakeDb:
    def __init__(self, fail: bool = False) -> None:
        self.added: list[Any] = []
        self.committed = False
        self.fail = fail

    async def __aenter__(self) -> "_FakeDb":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    def add(self, row: Any) -> None:
        self.added.append(row)

    async def commit(self) -> None:
        if self.fail:
            raise RuntimeError("database down")
        self.committed = True


async def test_sql_sink_writes_one_row_per_call() -> None:
    db = _FakeDb()
    sink = SqlInvocationSink(lambda: db, clock=lambda: NOW)  # type: ignore[arg-type,return-value]

    await sink.record(
        purpose="explain", input_ids={"record_id": RECORD}, duration_ms=12, outcome="ok"
    )

    [row] = db.added
    assert isinstance(row, ModelInvocation) and db.committed
    assert (row.purpose, row.input_ids, row.duration_ms, row.outcome, row.created_at) == (
        "explain",
        {"record_id": RECORD},
        12,
        "ok",
        NOW,
    )


async def test_a_failure_to_log_never_breaks_the_caller() -> None:
    sink = SqlInvocationSink(lambda: _FakeDb(fail=True))  # type: ignore[arg-type,return-value]

    await sink.record(purpose="embed", input_ids={"count": 1}, duration_ms=1, outcome="ok")


@pytest.mark.integration
@requires_db
async def test_sql_sink_persists_the_invocation(db_session: AsyncSession) -> None:
    sink = SqlInvocationSink(sessions_for(db_session), clock=lambda: NOW)
    logged = LoggedModelClient(StubModelClient(), sink)

    await logged.explain(
        breakdown=_breakdown(), notes=NO_NOTES, language="en", record_id=RECORD, job_id=JOB
    )

    rows = (
        await db_session.scalars(
            select(ModelInvocation).where(ModelInvocation.input_ids["record_id"].astext == RECORD)
        )
    ).all()
    assert len(rows) >= 1
    row = rows[-1]
    assert row.purpose == "explain" and row.outcome == "ok"
    assert row.input_ids == {"record_id": RECORD, "job_id": JOB, "language": "en"}
