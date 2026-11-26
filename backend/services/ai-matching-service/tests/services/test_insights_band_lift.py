"""Band_Lift_Estimate (skill-gap-insights task 1.2; requirements 2.1, 2.3, 2.4)."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.clients.notes import NotesRead
from app.core.config import BandThresholds
from app.models import Band, CandidateSnapshot, JobSnapshot
from app.services.embeddings import LocalEmbeddingClient
from app.services.insights.band_lift import (
    band_rises,
    lifted_band,
    lifted_score,
    requirement_counts,
)
from app.services.scorer import (
    WEIGHT_EVIDENCE,
    WEIGHT_NICE_TO_HAVE,
    WEIGHT_REQUIRED,
    score,
)
from app.services.skills import canonical_skills

NOW = datetime(2026, 11, 27, tzinfo=UTC)
DEFAULT = BandThresholds(recommended_min=70, possible_min=50)
NO_NOTES = NotesRead(record_id="rec-1")
EMBED = LocalEmbeddingClient(32)


def _components(
    required: float = 0.0, nice: float = 0.0, semantic: float = 0.0, evidence: float = 0.0
) -> dict[str, float]:
    return {
        "required": required,
        "nice_to_have": nice,
        "semantic": semantic,
        "evidence": evidence,
    }


def _job(required: list[str], nice: list[str], embedding: list[float] | None = None) -> JobSnapshot:
    return JobSnapshot(
        job_id="job-1",
        version=1,
        status="Open",
        title="Backend Engineer",
        company_name="Acme (invented)",
        description="Build services.",
        required_skills=required,
        nice_to_have_skills=nice,
        embedding=embedding,
        synced_at=NOW,
    )


def _candidate(facts: dict[str, Any], embedding: list[float] | None) -> CandidateSnapshot:
    return CandidateSnapshot(
        record_id="rec-1",
        account_identifier="acc-1",
        lifecycle_state="Approved_Active",
        eligible=True,
        facts_version_id="v1",
        profile={},
        facts=facts,
        skills=[],
        search_text="",
        embedding=embedding,
        notes_fingerprint="none",
        synced_at=NOW,
    )


# --- requirement_counts ------------------------------------------------------------


def test_counts_follow_the_scorer_rule_a_skill_in_both_lists_is_required() -> None:
    job = _job(["python", "docker", "python"], ["docker", "kafka"])

    assert requirement_counts(job) == (2, 1)


def test_counts_of_a_job_with_no_skills_are_zero() -> None:
    assert requirement_counts(_job([], [])) == (0, 0)


# --- lifted_score and lifted_band ----------------------------------------------------


def test_a_required_gap_adds_a_required_and_an_evidence_share() -> None:
    # Two required skills, one shown in practice: 27.5 + 7.5 + nice 15 + semantic 10 = 60.
    components = _components(required=27.5, nice=15.0, semantic=10.0, evidence=7.5)

    lifted = lifted_score(components, "required", (2, 0))

    expected = 60 + (WEIGHT_REQUIRED + WEIGHT_EVIDENCE) / 2
    assert lifted == int(expected + 0.5) == 95


def test_a_nice_to_have_gap_adds_a_nice_to_have_share() -> None:
    components = _components(required=55.0, nice=5.0, semantic=0.0, evidence=15.0)

    assert lifted_score(components, "nice_to_have", (1, 3)) == int(
        75 + WEIGHT_NICE_TO_HAVE / 3 + 0.5
    )


def test_the_lifted_score_is_clamped_at_100() -> None:
    components = _components(required=55.0, nice=15.0, semantic=15.0, evidence=15.0)

    assert lifted_score(components, "required", (1, 0)) == 100


@pytest.mark.parametrize(
    ("before", "after", "lifted"),
    [
        (14.4, 49, Band.STRETCH),
        (14.5, 50, Band.POSSIBLE_FIT),
        (34.4, 69, Band.POSSIBLE_FIT),
        (34.5, 70, Band.RECOMMENDED),
    ],
)
def test_each_band_floor_is_reached_exactly(before: float, after: int, lifted: Band) -> None:
    components = _components(required=before)

    assert lifted_score(components, "required", (2, 0)) == after
    assert lifted_band(components, "required", (2, 0), DEFAULT) is lifted


def test_custom_band_floors_are_used() -> None:
    bands = BandThresholds(recommended_min=90, possible_min=80)

    assert lifted_band(_components(required=50.0), "required", (2, 0), bands) is Band.POSSIBLE_FIT


@pytest.mark.parametrize("missing", ["required", "nice_to_have", "semantic", "evidence"])
def test_no_estimate_when_a_component_is_missing(missing: str) -> None:
    components: dict[str, Any] = _components(required=20.0)
    del components[missing]

    assert lifted_score(components, "required", (2, 1)) is None
    assert lifted_band(components, "required", (2, 1), DEFAULT) is None


def test_no_estimate_when_a_component_is_not_a_number() -> None:
    components: dict[str, Any] = {**_components(), "semantic": "high"}

    assert lifted_score(components, "required", (1, 0)) is None


def test_no_estimate_when_the_job_has_no_skill_of_that_severity() -> None:
    assert lifted_score(_components(), "required", (0, 2)) is None
    assert lifted_score(_components(), "nice_to_have", (2, 0)) is None


def test_no_estimate_for_an_unknown_severity() -> None:
    assert lifted_score(_components(), "optional", (2, 2)) is None


def test_band_rises_only_for_a_higher_band() -> None:
    assert band_rises(Band.STRETCH, Band.POSSIBLE_FIT)
    assert band_rises(Band.POSSIBLE_FIT, Band.RECOMMENDED)
    assert not band_rises(Band.POSSIBLE_FIT, Band.POSSIBLE_FIT)
    assert not band_rises(Band.RECOMMENDED, Band.RECOMMENDED)
    assert not band_rises(Band.STRETCH, None)


# --- property: the estimate agrees with a full re-score ----------------------------

_AMBIGUOUS = set(
    json.loads(
        (Path(__file__).resolve().parents[2] / "app" / "data" / "skills.json").read_text(
            encoding="utf-8"
        )
    )["ambiguous"]
)
# Bare ambiguous names never count in free text, so they cannot be "shown in practice"
# by the sentence below; they are left out of this property.
_SKILLS = sorted(canonical_skills() - _AMBIGUOUS)
_skill = st.sampled_from(_SKILLS)


@st.composite
def _pair(draw: st.DrawFn) -> tuple[CandidateSnapshot, JobSnapshot]:
    listed = draw(st.lists(_skill, max_size=6))
    practiced = draw(st.lists(_skill, max_size=6))
    facts: dict[str, Any] = {f"skill_{i}": s for i, s in enumerate(listed, 1)}
    facts.update(
        {f"experience_{i}": f"Worked with {s} on a team" for i, s in enumerate(practiced, 1)}
    )
    text = draw(st.one_of(st.none(), st.text(max_size=30)))
    embedding = None if text is None else EMBED.embed_one(text)
    required = draw(st.lists(_skill, min_size=1, max_size=6))
    nice = draw(st.lists(_skill, max_size=4))
    return _candidate(facts, embedding), _job(required, nice, embedding)


@settings(max_examples=300)
@given(_pair(), st.data())
def test_the_estimate_matches_a_full_rescore_away_from_rounding_edges(
    pair: tuple[CandidateSnapshot, JobSnapshot], data: st.DataObject
) -> None:
    candidate, job = pair
    before = score(candidate, job, NO_NOTES, DEFAULT)
    assume(before.gaps)
    gap = data.draw(st.sampled_from(before.gaps))

    shown = _candidate(
        {**candidate.facts, "experience_new": f"Worked with {gap.requirement} on a team"},
        candidate.embedding,
    )
    after = score(shown, job, NO_NOTES, DEFAULT)
    # Only this one Gap may close; otherwise the sentence evidenced a second skill too.
    assume(len(after.gaps) == len(before.gaps) - 1)

    counts = requirement_counts(job)
    estimate = lifted_score(before.components, gap.severity, counts)
    assert estimate is not None

    # Within 0.02 points of a rounding edge the stored two-decimal components may
    # round the other way; everywhere else the estimate is exact.
    delta = (
        (WEIGHT_REQUIRED + WEIGHT_EVIDENCE) / counts[0]
        if gap.severity == "required"
        else WEIGHT_NICE_TO_HAVE / counts[1]
    )
    raw = sum(before.components.values()) + delta
    near_edge = abs((raw % 1) - 0.5) <= 0.03
    if near_edge:
        assert abs(estimate - after.score) <= 1
    else:
        assert estimate == after.score
        assert lifted_band(before.components, gap.severity, counts, DEFAULT) is after.band
