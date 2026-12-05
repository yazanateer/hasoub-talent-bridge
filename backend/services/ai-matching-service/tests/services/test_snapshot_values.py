"""What a snapshot may hold: the pure builders and the property P6 (task 9)."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.clients.candidate_profiles import EligibleProfile, ProfileFields
from app.clients.jobs import JobRead
from app.clients.notes import AiUsableNote, NotesRead, notes_fingerprint
from app.core.config import BandThresholds
from app.models import CandidateSnapshot, JobSnapshot
from app.services.assistant.topics import Topic
from app.services.invocations import LoggedModelClient
from app.services.job_drafts import JobFieldDraft
from app.services.model_client import (
    AnswerDraft,
    AnswerFact,
    AnswerHelp,
    ExplanationDraft,
    ExtractedFieldDraft,
    GuidanceDraft,
    JobRef,
    Lang,
    ProfileFacts,
    QueryIntent,
    RouteDraft,
    StubModelClient,
)
from app.services.scorer import Gap, ScoreBreakdown, score
from app.services.session import Role
from app.services.snapshot import build_candidate, build_job, matching_facts
from tests.fakes import FakeCandidateWorld, RecordingEmbeddings

NOW = datetime(2026, 11, 13, tzinfo=UTC)
RECORD = "rec-1"


def _profile(
    *,
    facts: dict[str, Any] | None | bool = True,
    lifecycle_state: str = "Approved_Active",
    record_id: str = RECORD,
    **fields: Any,
) -> EligibleProfile:
    confirmed = facts is not None and facts is not False
    profile_fields: dict[str, Any] = {
        "full_name": "Dana Example",
        "location": "Haifa, Israel",
        "years_experience": 2,
        "desired_title": "Backend Developer",
        "key_skills": ["Python", "k8s"],
        "preferred_languages": ["ar", "he"],
        "summary": "Builds APIs with FastAPI.",
    }
    profile_fields.update(fields)
    return EligibleProfile(
        record_id=record_id,
        account_identifier="acc-1",
        lifecycle_state=lifecycle_state,
        facts_version_id="facts-v1" if confirmed else None,
        profile=ProfileFields(**profile_fields),
        facts=(
            {"skill_1": "Docker", "education": "BSc; final project in SQL"}
            if facts is True
            else (facts or None)
        ),
        updated_at=NOW,
    )


def _notes(*texts: str, record_id: str = RECORD) -> NotesRead:
    notes = tuple(
        AiUsableNote(note_id=f"note-{i}", text=text, updated_at=NOW) for i, text in enumerate(texts)
    )
    return NotesRead(record_id=record_id, notes=notes, fingerprint=notes_fingerprint(notes))


# --- eligibility -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("lifecycle_state", "confirmed", "eligible"),
    [
        ("Approved_Active", True, True),
        ("Registered", True, True),
        ("Under_Review", True, True),
        ("Placed", True, True),
        ("Declined", True, False),  # 4.3
        ("Approved_Active", False, False),  # 5.9: parsed but not confirmed
        ("Declined", False, False),
    ],
)
def test_eligible_only_when_not_declined_and_facts_are_confirmed(
    lifecycle_state: str, confirmed: bool, eligible: bool
) -> None:
    values = build_candidate(_profile(lifecycle_state=lifecycle_state, facts=confirmed), _notes())

    assert values.eligible is eligible
    assert (values.facts_version_id is not None) is confirmed


def test_an_unconfirmed_profile_has_no_facts_in_its_snapshot() -> None:
    values = build_candidate(_profile(facts=None), _notes())

    assert values.facts == {} and values.facts_version_id is None
    assert "Docker" not in values.search_text


# --- content ---------------------------------------------------------------------


def test_snapshot_values_are_built_from_profile_facts_and_notes() -> None:
    values = build_candidate(_profile(), _notes("Showed Terraform in the interview."))

    assert values.record_id == RECORD and values.account_identifier == "acc-1"
    assert values.lifecycle_state == "Approved_Active"
    assert values.profile == {
        "full_name": "Dana Example",
        "location": "Haifa, Israel",
        "years_experience": 2,
        "desired_title": "Backend Developer",
        "key_skills": ["Python", "k8s"],
        "preferred_languages": ["ar", "he"],
        "summary": "Builds APIs with FastAPI.",
    }
    assert values.facts == {"skill_1": "Docker", "education": "BSc; final project in SQL"}
    # Canonical tokens from the profile, the facts and the AI-usable note, sorted.
    assert values.skills == ["docker", "fastapi", "kubernetes", "python", "sql", "terraform"]
    assert values.location_norm == "haifa"
    assert values.years_experience == 2
    assert values.notes_fingerprint == _notes("Showed Terraform in the interview.").fingerprint
    for expected in ("Dana Example", "Backend Developer", "FastAPI", "Docker", "SQL", "Terraform"):
        assert expected in values.search_text
    assert values.embedding_input == values.search_text


def test_skills_are_canonical_across_scripts() -> None:
    values = build_candidate(
        _profile(key_skills=["بايثون"], summary="עבדתי עם קוברנטיס", facts={"skill_1": "דוקר"}),
        _notes(),
    )

    assert values.skills == ["docker", "kubernetes", "python"]


def test_unknown_location_is_none_and_no_notes_is_the_none_fingerprint() -> None:
    values = build_candidate(_profile(location="Somewhere else"), _notes())

    assert values.location_norm is None
    assert values.notes_fingerprint == "none"


def test_notes_of_another_candidate_are_refused() -> None:
    with pytest.raises(ValueError, match="another candidate"):
        build_candidate(_profile(), _notes("x", record_id="rec-2"))


def test_building_is_deterministic() -> None:
    assert build_candidate(_profile(), _notes("b", "a")) == build_candidate(
        _profile(), _notes("b", "a")
    )


# --- contact details (NFR 1.3) ----------------------------------------------------


def test_contact_details_never_land_in_the_snapshot() -> None:
    leaked = {
        "full_name": "Dana Example",
        "email": "dana.cv@example.com",
        "phone": "+972 50-123-4567",
        "profile_url": "linkedin.com/in/dana",
        # Named unexpectedly: caught by the value, not the name.
        "reach_me": "dana.other@example.org",
        "cell": "050 765 4321",
        "portfolio": "https://dana.example.dev/work",
        "skill_1": "Python",
    }

    values = build_candidate(_profile(facts=leaked), _notes())

    assert values.facts == {"full_name": "Dana Example", "skill_1": "Python"}
    stored = json.dumps([values.facts, values.profile, values.search_text, values.skills])
    for secret in ("@example", "123-4567", "765 4321", "linkedin.com", "example.dev"):
        assert secret not in stored, secret
    assert not {"contact_email", "phone_number"} & set(values.profile)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("email", "x"),
        ("Phone_Number", "x"),
        ("home_address", "x"),
        ("linkedin", "x"),
        ("anything", "someone@example.com"),
        ("anything", "+972501234567"),
        ("anything", "www.example.com/me"),
        ("anything", "github.com/dana"),
    ],
)
def test_a_fact_is_dropped_by_its_name_or_by_its_value(name: str, value: str) -> None:
    assert matching_facts({name: value, "skill_1": "Python"}) == {"skill_1": "Python"}


@pytest.mark.parametrize(
    "value",
    [
        "Python",
        "BSc Computer Science, 2021 to 2024",
        "Built 3 services",
        "Team of 12",
        ["a", "b"],
        # A range of years is a date, not a phone number (issue #82).
        "2021-2026",
        "2019 - 2021",
    ],
)
def test_ordinary_facts_are_kept(value: Any) -> None:
    assert matching_facts({"experience_1": value}) == {"experience_1": value}
    assert matching_facts(None) == {}


# --- jobs ------------------------------------------------------------------------


def _job(**overrides: Any) -> JobRead:
    values: dict[str, Any] = {
        "job_id": "job-1",
        "version": 3,
        "title": "Backend Engineer",
        "company_name": "Acme (invented)",
        "location": "Haifa",
        "remote": "hybrid",
        "employment_type": "full_time",
        "seniority": "junior",
        "description": "Build services.",
        "required_skills": ["Python", "k8s", "Kubernetes", "salesforce"],
        "nice_to_have_skills": ["Docker", "python", "Kafka"],
        "status": "Open",
        "updated_at": NOW,
    }
    values.update(overrides)
    return JobRead(**values)


def test_job_skills_are_canonical_unique_and_required_wins() -> None:
    values = build_job(_job())

    assert values.required_skills == ["python", "kubernetes", "salesforce"]
    assert values.nice_to_have_skills == ["docker", "kafka"]
    assert (values.job_id, values.version, values.status) == ("job-1", 3, "Open")
    assert values.embedding_input.startswith("Backend Engineer")
    assert "Build services." in values.embedding_input and "kubernetes" in values.embedding_input


def test_job_without_skills() -> None:
    values = build_job(_job(required_skills=[], nice_to_have_skills=[]))

    assert values.required_skills == [] and values.nice_to_have_skills == []
    assert values.embedding_input == "Backend Engineer \nBuild services."


# --- property P6: a human-only note has no path into a snapshot or a model input ---


class RecordingModel:
    """Delegates to the stub and keeps every input it was given, serialized."""

    def __init__(self) -> None:
        self._stub = StubModelClient()
        self.inputs: list[str] = []

    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]:
        self.inputs.append(raw_text)
        return await self._stub.extract(raw_text=raw_text)

    async def extract_job(
        self, *, title: str, location_text: str, source_content: str
    ) -> list[JobFieldDraft]:
        self.inputs.append(source_content)
        return await self._stub.extract_job(
            title=title, location_text=location_text, source_content=source_content
        )

    async def explain(self, *, breakdown: ScoreBreakdown, language: Lang) -> ExplanationDraft:
        self.inputs.append(repr(breakdown))
        return await self._stub.explain(breakdown=breakdown, language=language)

    async def guide(
        self, *, profile: ProfileFacts, gaps: Sequence[Gap], language: Lang
    ) -> list[GuidanceDraft]:
        self.inputs.append(repr((profile, list(gaps))))
        return await self._stub.guide(profile=profile, gaps=gaps, language=language)

    async def parse_query(self, *, query: str, jobs: Sequence[JobRef] = ()) -> QueryIntent:
        self.inputs.append(repr((query, list(jobs))))
        return await self._stub.parse_query(query=query, jobs=jobs)

    async def route_question(
        self, *, question: str, role: Role, topics: Sequence[Topic], language: Lang
    ) -> RouteDraft:
        self.inputs.append(repr((question, role, list(topics))))
        return await self._stub.route_question(
            question=question, role=role, topics=topics, language=language
        )

    async def answer(
        self,
        *,
        question: str,
        language: Lang,
        facts: Sequence[AnswerFact],
        help: Sequence[AnswerHelp],
    ) -> AnswerDraft:
        self.inputs.append(repr((question, list(facts), list(help))))
        return await self._stub.answer(question=question, language=language, facts=facts, help=help)


class _NullSink:
    async def record(self, **_: Any) -> None:
        return None


_words = st.lists(
    st.sampled_from(
        [
            "kubernetes",
            "python",
            "docker",
            "calm",
            "late",
            "strong",
            "weak",
            "family",
            "visa",
            "debt",
        ]
    ),
    min_size=1,
    max_size=5,
).map(" ".join)


@settings(max_examples=100, deadline=None)
@given(
    human_only=st.lists(_words, min_size=1, max_size=3),
    ai_usable=st.lists(_words, max_size=3),
    marker=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=6, max_size=12),
)
async def test_p6_human_only_text_never_reaches_a_snapshot_or_a_model_input(
    human_only: list[str], ai_usable: list[str], marker: str
) -> None:
    """6.1, 6.5: the owner holds a human-only note; nothing on our side can see it."""
    secret = f"HUMANONLY-{marker}"
    world = FakeCandidateWorld()
    world.records[RECORD] = _profile()
    world.ai_usable[RECORD] = [
        AiUsableNote(note_id=f"note-{i}", text=text, updated_at=NOW)
        for i, text in enumerate(ai_usable)
    ]
    # The human-only notes carry the marker and ordinary words that also appear
    # in AI-usable notes; only the marker is unique to them.
    world.human_only[RECORD] = [f"{secret} {text}" for text in human_only]
    assume(secret not in json.dumps(world.records[RECORD].model_dump(mode="json")))

    # Everything ai-matching-service does with this candidate, through its clients.
    profile = await world.profiles.get_profile(RECORD)
    assert profile is not None
    notes = await world.notes.ai_usable_notes(RECORD)
    values = build_candidate(profile, notes)
    embeddings = RecordingEmbeddings(32)
    [vector] = await embeddings.embed([values.embedding_input], record_id=RECORD)
    candidate = CandidateSnapshot(
        record_id=values.record_id,
        account_identifier=values.account_identifier,
        lifecycle_state=values.lifecycle_state,
        eligible=values.eligible,
        facts_version_id=values.facts_version_id,
        profile=values.profile,
        facts=values.facts,
        skills=values.skills,
        search_text=values.search_text,
        embedding=vector,
        notes_fingerprint=values.notes_fingerprint,
        synced_at=NOW,
    )
    job_values = build_job(_job())
    job = JobSnapshot(
        job_id=job_values.job_id,
        version=job_values.version,
        status=job_values.status,
        title=job_values.title,
        company_name=job_values.company_name,
        description=job_values.description,
        required_skills=job_values.required_skills,
        nice_to_have_skills=job_values.nice_to_have_skills,
        embedding=vector,
        synced_at=NOW,
    )
    breakdown = score(candidate, job, notes, BandThresholds(70, 50))
    model = RecordingModel()
    explanation = await LoggedModelClient(model, _NullSink()).explain(
        breakdown=breakdown, notes=notes, language="en", record_id=RECORD, job_id=job.job_id
    )

    everything = json.dumps(
        {
            "search_text": values.search_text,
            "facts": values.facts,
            "profile": values.profile,
            "skills": values.skills,
            "embedding_inputs": embeddings.inputs,
            "model_inputs": model.inputs,
            "explanation": explanation.to_json(),
            "notes_read": [note.text for note in notes.notes],
        },
        ensure_ascii=False,
    )
    assert secret not in everything
    # The AI-usable notes, by contrast, are used (6.3).
    for text in ai_usable:
        assert text in values.search_text
