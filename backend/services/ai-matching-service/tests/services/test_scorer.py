"""MatchScorer: unit tests and the properties P1 to P4 (matching-and-scoring task 7)."""

import copy
from datetime import UTC, datetime
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.clients.notes import AiUsableNote, NotesRead
from app.core.config import BandThresholds
from app.models import Band, CandidateSnapshot, JobSnapshot
from app.services.embeddings import LocalEmbeddingClient
from app.services.scorer import (
    LISTED_ONLY_CREDIT,
    WEIGHT_EVIDENCE,
    WEIGHT_NICE_TO_HAVE,
    WEIGHT_REQUIRED,
    WEIGHT_SEMANTIC,
    EvidenceRef,
    Gap,
    ScoreBreakdown,
    band_for,
    score,
)
from app.services.skills import canonical_skills

NOW = datetime(2026, 11, 13, tzinfo=UTC)
DEFAULT = BandThresholds(recommended_min=70, possible_min=50)
NO_NOTES = NotesRead(record_id="rec-1")
EMBED = LocalEmbeddingClient(32)


def _candidate(
    facts: dict[str, Any] | None = None,
    profile: dict[str, Any] | None = None,
    *,
    embedding: list[float] | None = None,
    years: int | None = None,
) -> CandidateSnapshot:
    return CandidateSnapshot(
        record_id="rec-1",
        account_identifier="acc-1",
        lifecycle_state="Approved_Active",
        eligible=True,
        facts_version_id="v1",
        profile=profile if profile is not None else {},
        facts=facts if facts is not None else {},
        skills=[],
        years_experience=years,
        search_text="",
        embedding=embedding,
        notes_fingerprint="none",
        synced_at=NOW,
    )


def _job(
    required: list[str] | None = None,
    nice: list[str] | None = None,
    *,
    embedding: list[float] | None = None,
) -> JobSnapshot:
    return JobSnapshot(
        job_id="job-1",
        version=1,
        status="Open",
        title="Backend Engineer",
        company_name="Acme (invented)",
        description="Build services.",
        required_skills=required or [],
        nice_to_have_skills=nice or [],
        embedding=embedding,
        synced_at=NOW,
    )


def _score(
    candidate: CandidateSnapshot, job: JobSnapshot, notes: NotesRead = NO_NOTES
) -> ScoreBreakdown:
    return score(candidate, job, notes, DEFAULT)


# --- bands -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "band"),
    [
        (0, Band.STRETCH),
        (49, Band.STRETCH),
        (50, Band.POSSIBLE_FIT),
        (69, Band.POSSIBLE_FIT),
        (70, Band.RECOMMENDED),
        (100, Band.RECOMMENDED),
    ],
)
def test_default_band_boundaries(value: int, band: Band) -> None:
    assert band_for(value, DEFAULT) is band


@pytest.mark.parametrize(
    ("value", "band"),
    [
        (59, Band.STRETCH),
        (60, Band.POSSIBLE_FIT),
        (79, Band.POSSIBLE_FIT),
        (80, Band.RECOMMENDED),
    ],
)
def test_custom_band_boundaries(value: int, band: Band) -> None:
    assert band_for(value, BandThresholds(recommended_min=80, possible_min=60)) is band


def test_weights_add_up_to_one_hundred() -> None:
    assert WEIGHT_REQUIRED + WEIGHT_NICE_TO_HAVE + WEIGHT_SEMANTIC + WEIGHT_EVIDENCE == 100
    assert (WEIGHT_REQUIRED, WEIGHT_NICE_TO_HAVE, WEIGHT_SEMANTIC, WEIGHT_EVIDENCE) == (
        55,
        15,
        15,
        15,
    )


# --- strengths, uncertainties, gaps ----------------------------------------------


def test_missing_required_and_nice_to_have_skills_are_gaps_with_their_severity() -> None:
    result = _score(
        _candidate({"experience_1": "Built APIs in Python"}), _job(["python", "docker"], ["kafka"])
    )

    assert [s.requirement for s in result.strengths] == ["python"]
    assert result.gaps == (
        Gap(requirement="docker", severity="required"),
        Gap(requirement="kafka", severity="nice_to_have"),
    )
    assert result.uncertainties == ()


def test_a_skill_that_is_only_listed_is_an_uncertainty_with_its_evidence() -> None:
    result = _score(_candidate({"skill_1": "Docker"}), _job(["docker"]))

    [uncertainty] = result.uncertainties
    assert uncertainty.requirement == "docker"
    assert uncertainty.evidence == EvidenceRef(kind="fact", key="skill_1", snippet="Docker")
    assert result.strengths == () and result.gaps == ()
    assert result.components["required"] == pytest.approx(WEIGHT_REQUIRED * LISTED_ONLY_CREDIT)
    assert result.components["evidence"] == 0.0


def test_academic_project_and_volunteering_evidence_is_a_strength_like_work() -> None:
    job = _job(["python", "sql", "docker"])
    studied = _candidate(
        {
            "education": "BSc; final project in Python",
            "volunteering": "Taught SQL to pupils",
            "project_1": "Deployed with Docker",
        }
    )
    worked = _candidate(
        {
            "experience_1": "Python services",
            "experience_2": "SQL reporting",
            "experience_3": "Docker in production",
        }
    )

    academic, professional = _score(studied, job), _score(worked, job)

    assert [(s.requirement, s.evidence.key) for s in academic.strengths] == [
        ("python", "education"),
        ("sql", "volunteering"),
        ("docker", "project_1"),
    ]
    assert academic.score == professional.score  # 1.8: no penalty for missing work years
    assert academic.components["required"] == WEIGHT_REQUIRED
    assert academic.components["evidence"] == WEIGHT_EVIDENCE


def test_context_evidence_is_preferred_over_a_listing_of_the_same_skill() -> None:
    result = _score(
        _candidate({"skill_1": "Python", "experience_1": "Five services in Python"}),
        _job(["python"]),
    )

    [strength] = result.strengths
    assert strength.evidence.kind == "fact" and strength.evidence.key == "experience_1"
    assert result.uncertainties == ()


def test_profile_fields_are_evidence_too() -> None:
    result = _score(
        _candidate(
            {}, {"key_skills": ["Docker", "SQL"], "summary": "Backend developer using Python"}
        ),
        _job(["python", "docker"]),
    )

    assert [(s.requirement, s.evidence.kind, s.evidence.key) for s in result.strengths] == [
        ("python", "profile", "summary")
    ]
    assert [(u.requirement, u.evidence.kind, u.evidence.key) for u in result.uncertainties] == [
        ("docker", "profile", "key_skills")
    ]


def test_name_and_location_are_never_evidence() -> None:
    result = _score(
        _candidate({}, {"full_name": "Python Docker", "location": "SQL city"}),
        _job(["python", "docker", "sql"]),
    )

    assert result.strengths == () and result.uncertainties == ()
    assert len(result.gaps) == 3


def test_an_ai_usable_note_is_evidence_and_cites_the_note() -> None:
    notes = NotesRead(
        record_id="rec-1",
        notes=(
            AiUsableNote(
                note_id="note-7", text="Strong in Kubernetes on our hackathon.", updated_at=NOW
            ),
        ),
        fingerprint="f",
    )

    result = _score(_candidate({}), _job(["kubernetes"]), notes)

    [strength] = result.strengths
    assert strength.evidence.kind == "note" and strength.evidence.key == "note-7"
    assert "Kubernetes" in strength.evidence.snippet


def test_a_skill_in_another_script_is_not_a_gap() -> None:
    """2.6: the Job says kubernetes; the CV says it in Hebrew and in Arabic."""
    hebrew = _score(
        _candidate({"experience_1": "עבדתי עם קוברנטיס בפרודקשן"}), _job(["kubernetes"])
    )
    arabic = _score(_candidate({"experience_1": "عملت مع كوبرنيتس"}), _job(["k8s"]))

    assert [s.requirement for s in hebrew.strengths] == ["kubernetes"]
    assert [s.requirement for s in arabic.strengths] == ["k8s"]
    assert hebrew.gaps == () and arabic.gaps == ()


def test_a_requirement_outside_the_vocabulary_is_matched_as_a_whole_word() -> None:
    job = _job(["salesforce", "sap"])
    found = _score(_candidate({"experience_1": "Admin of Salesforce for two years"}), job)
    not_found = _score(_candidate({"experience_1": "Salesforces and sapphire"}), job)

    assert [s.requirement for s in found.strengths] == ["salesforce"]
    assert [g.requirement for g in found.gaps] == ["sap"]
    assert [g.requirement for g in not_found.gaps] == ["salesforce", "sap"]


def test_aliases_are_one_requirement_and_required_wins_over_nice_to_have() -> None:
    result = _score(_candidate({}), _job(["k8s", "Kubernetes", "python"], ["python", "docker"]))

    assert [(g.requirement, g.severity) for g in result.gaps] == [
        ("k8s", "required"),
        ("python", "required"),
        ("docker", "nice_to_have"),
    ]


def test_a_gap_is_never_added_to_the_candidate() -> None:
    """2.3, 2.4: scoring reads; it does not write to the snapshot, the job or the notes."""
    candidate = _candidate({"skill_1": "Python"}, {"key_skills": ["sql"]})
    job = _job(["python", "docker"], ["kafka"])
    before = (
        copy.deepcopy(candidate.facts),
        copy.deepcopy(candidate.profile),
        list(candidate.skills),
    )
    job_before = (list(job.required_skills), list(job.nice_to_have_skills))

    _score(candidate, job)

    assert (candidate.facts, candidate.profile, list(candidate.skills)) == before
    assert (list(job.required_skills), list(job.nice_to_have_skills)) == job_before


# --- components ------------------------------------------------------------------


def test_a_job_with_no_requirements_has_nothing_missing() -> None:
    result = _score(_candidate({}), _job())

    assert result.gaps == () and result.strengths == () and result.uncertainties == ()
    assert result.components == {
        "required": 55.0,
        "nice_to_have": 15.0,
        "semantic": 0.0,
        "evidence": 15.0,
    }
    assert result.score == 85


def test_semantic_component_follows_the_stored_embeddings() -> None:
    vector = EMBED.embed_one("python backend developer")
    other = EMBED.embed_one("pastry chef sourdough bread")
    job = _job(["python"], embedding=vector)

    same = _score(_candidate({}, embedding=vector), job)
    far = _score(_candidate({}, embedding=other), job)
    missing = _score(_candidate({}, embedding=None), job)
    wrong_width = _score(_candidate({}, embedding=[1.0, 0.0]), job)
    opposite = _score(_candidate({}, embedding=[-x for x in vector]), job)

    assert same.components["semantic"] == pytest.approx(WEIGHT_SEMANTIC)
    assert 0.0 <= far.components["semantic"] < same.components["semantic"]
    assert missing.components["semantic"] == 0.0
    assert wrong_width.components["semantic"] == 0.0
    assert opposite.components["semantic"] == 0.0  # never negative


def test_score_is_the_rounded_sum_of_its_components() -> None:
    vector = EMBED.embed_one("python docker sql")
    result = _score(
        _candidate({"skill_1": "Python", "experience_1": "Docker in production"}, embedding=vector),
        _job(["python", "docker", "sql"], ["kafka"], embedding=EMBED.embed_one("python docker")),
    )

    assert result.score == pytest.approx(sum(result.components.values()), abs=0.51)
    assert result.band is band_for(result.score, DEFAULT)


def test_a_profile_that_only_lists_skills_can_be_a_possible_fit_but_never_recommended() -> None:
    skills = ["python", "sql", "docker", "git"]
    vector = EMBED.embed_one("anything")
    listed = _candidate({f"skill_{i}": s for i, s in enumerate(skills, 1)}, embedding=vector)

    result = _score(listed, _job(skills[:3], skills[3:], embedding=vector))

    assert len(result.uncertainties) == 4 and result.strengths == ()
    assert (
        result.score == 68
    )  # 55*0.75 + 15*0.75 + 15 + 0, the ceiling without evidence in practice
    assert result.band is Band.POSSIBLE_FIT


def test_years_of_experience_are_not_an_input() -> None:
    job = _job(["python"])

    scores = {
        _score(
            _candidate({"experience_1": "Python"}, {"years_experience": years}, years=years), job
        ).score
        for years in (None, 0, 1, 5, 30)
    }

    assert len(scores) == 1


def test_same_inputs_give_the_identical_breakdown() -> None:
    candidate = _candidate(
        {"skill_1": "Python", "education": "Project in Docker", "experience_1": "SQL"},
        {"key_skills": ["git"], "summary": "Backend"},
        embedding=EMBED.embed_one("backend python"),
    )
    job = _job(["python", "docker", "sql", "git"], ["kafka"], embedding=EMBED.embed_one("backend"))

    assert _score(candidate, job) == _score(candidate, job)


# --- properties (hypothesis) -----------------------------------------------------

VOCABULARY = sorted(canonical_skills())
UNKNOWN = ["salesforce", "sap", "cobol"]
PLACEMENTS = ("listed", "context", "academic", "profile_listed", "summary")
_skill = st.sampled_from(VOCABULARY + UNKNOWN)


@st.composite
def _candidates(draw: st.DrawFn) -> tuple[CandidateSnapshot, NotesRead]:
    placed = draw(st.lists(st.tuples(_skill, st.sampled_from(PLACEMENTS)), max_size=10))
    facts: dict[str, Any] = {}
    key_skills: list[str] = []
    summary: list[str] = []
    for index, (skill, placement) in enumerate(placed, 1):
        if placement == "listed":
            facts[f"skill_{index}"] = skill
        elif placement == "context":
            facts[f"experience_{index}"] = f"Worked with {skill} on a team"
        elif placement == "academic":
            facts[f"project_{index}"] = f"Course project built with {skill}"
        elif placement == "profile_listed":
            key_skills.append(skill)
        else:
            summary.append(skill)
    profile = {
        "key_skills": key_skills,
        "summary": "Uses " + ", ".join(summary) if summary else None,
    }
    noted = draw(st.lists(_skill, max_size=3))
    notes = NotesRead(
        record_id="rec-1",
        notes=tuple(
            AiUsableNote(
                note_id=f"note-{i}", text=f"Showed {skill} in the interview", updated_at=NOW
            )
            for i, skill in enumerate(noted)
        ),
        fingerprint="f" if noted else "none",
    )
    text = draw(st.one_of(st.none(), st.text(max_size=40)))
    embedding = None if text is None else EMBED.embed_one(text)
    return _candidate(facts, profile, embedding=embedding), notes


@st.composite
def _jobs(draw: st.DrawFn) -> JobSnapshot:
    required = draw(st.lists(_skill, max_size=6))
    nice = draw(st.lists(_skill, max_size=4))
    text = draw(st.one_of(st.none(), st.text(max_size=40)))
    return _job(required, nice, embedding=None if text is None else EMBED.embed_one(text))


@st.composite
def _thresholds(draw: st.DrawFn) -> BandThresholds:
    possible = draw(st.integers(min_value=0, max_value=99))
    recommended = draw(st.integers(min_value=possible + 1, max_value=100))
    return BandThresholds(recommended_min=recommended, possible_min=possible)


@settings(max_examples=200)
@given(_candidates(), _jobs(), _thresholds())
def test_p1_score_is_in_range_and_the_band_matches_the_thresholds(
    candidate_and_notes: tuple[CandidateSnapshot, NotesRead],
    job: JobSnapshot,
    bands: BandThresholds,
) -> None:
    candidate, notes = candidate_and_notes

    result = score(candidate, job, notes, bands)

    assert isinstance(result.score, int) and 0 <= result.score <= 100
    if result.score >= bands.recommended_min:
        assert result.band is Band.RECOMMENDED
    elif result.score >= bands.possible_min:
        assert result.band is Band.POSSIBLE_FIT
    else:
        assert result.band is Band.STRETCH
    assert all(value >= 0.0 for value in result.components.values())


@settings(max_examples=200)
@given(_candidates(), _jobs())
def test_p2_same_inputs_give_the_identical_breakdown(
    candidate_and_notes: tuple[CandidateSnapshot, NotesRead], job: JobSnapshot
) -> None:
    candidate, notes = candidate_and_notes

    assert score(candidate, job, notes, DEFAULT) == score(candidate, job, notes, DEFAULT)


@settings(max_examples=200)
@given(_candidates(), _jobs())
def test_p3_every_requirement_is_exactly_one_of_strength_uncertainty_or_gap(
    candidate_and_notes: tuple[CandidateSnapshot, NotesRead], job: JobSnapshot
) -> None:
    candidate, notes = candidate_and_notes

    result = score(candidate, job, notes, DEFAULT)

    classified = (
        [s.requirement for s in result.strengths]
        + [u.requirement for u in result.uncertainties]
        + [g.requirement for g in result.gaps]
    )
    assert len(classified) == len(set(classified))  # nothing twice
    # Every distinct skill the job names appears once; a skill in both lists is required.
    required = list(dict.fromkeys(job.required_skills))
    nice = [s for s in dict.fromkeys(job.nice_to_have_skills) if s not in required]
    assert sorted(classified) == sorted(required + nice)
    severities = {g.requirement: g.severity for g in result.gaps}
    assert all(severities[s] == "required" for s in required if s in severities)
    assert all(severities[s] == "nice_to_have" for s in nice if s in severities)
    # 2.1: every Strength and Uncertainty carries evidence that points somewhere real.
    refs = [s.evidence for s in result.strengths] + [u.evidence for u in result.uncertainties]
    for ref in refs:
        assert ref.snippet
        if ref.kind == "fact":
            assert ref.key in candidate.facts
        elif ref.kind == "profile":
            assert ref.key in candidate.profile
        else:
            assert ref.key in {note.note_id for note in notes.notes}


@settings(max_examples=200)
@given(
    _candidates(),
    _jobs(),
    st.integers(min_value=0, max_value=20),
    st.integers(min_value=0, max_value=20),
)
def test_p4_more_years_of_experience_never_lower_the_score(
    candidate_and_notes: tuple[CandidateSnapshot, NotesRead],
    job: JobSnapshot,
    years: int,
    extra: int,
) -> None:
    candidate, notes = candidate_and_notes
    junior = _candidate(
        dict(candidate.facts),
        {**candidate.profile, "years_experience": years},
        embedding=candidate.embedding,
        years=years,
    )
    senior = _candidate(
        dict(candidate.facts),
        {**candidate.profile, "years_experience": years + extra},
        embedding=candidate.embedding,
        years=years + extra,
    )

    assert score(senior, job, notes, DEFAULT).score >= score(junior, job, notes, DEFAULT).score
