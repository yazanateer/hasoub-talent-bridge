"""Grounding of model wording, and the property P5 (matching-and-scoring task 8.2)."""

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.clients.notes import NotesRead
from app.core.config import BandThresholds
from app.models import Band, CandidateSnapshot, JobSnapshot
from app.services.grounding import (
    Explanation,
    ground_explanation,
    ground_guidance,
    split_sentences,
)
from app.services.model_client import (
    DraftItem,
    ExplanationDraft,
    GuidanceDraft,
    ListedSkill,
    ProfileFacts,
    StubModelClient,
    resolve_language,
)
from app.services.scorer import EvidenceRef, Gap, ScoreBreakdown, Strength, Uncertainty, score
from app.services.skills import canonical_skills, find_skills, normalize
from tests.services.test_scorer import _candidates, _jobs

SQL = Strength("sql", EvidenceRef("fact", "education", "Final project: reports in SQL"))
GIT = Strength("git", EvidenceRef("profile", "summary", "Uses Git daily"), "nice_to_have")
PYTHON = Uncertainty("python", EvidenceRef("fact", "skill_1", "Python"))
DOCKER = Gap("docker", "required")
KAFKA = Gap("kafka", "nice_to_have")
BREAKDOWN = ScoreBreakdown(
    score=41,
    band=Band.STRETCH,
    strengths=(SQL, GIT),
    gaps=(DOCKER, KAFKA),
    uncertainties=(PYTHON,),
    components={"required": 32.08, "nice_to_have": 7.5, "semantic": 0.0, "evidence": 5.0},
)


def _draft(reason: str = "A fair match.", **overrides: Any) -> ExplanationDraft:
    values: dict[str, Any] = {
        "reason": reason,
        "strengths": (DraftItem("sql", "education"), DraftItem("git", "summary")),
        "gaps": (DOCKER, KAFKA),
        "uncertainties": (DraftItem("python", "skill_1"),),
    }
    values.update(overrides)
    return ExplanationDraft(**values)


# --- explanation: items ----------------------------------------------------------


def test_a_grounded_draft_is_kept_whole() -> None:
    explanation = ground_explanation(_draft(), BREAKDOWN)

    assert explanation == Explanation(
        reason="A fair match.",
        strengths=(SQL, GIT),
        gaps=(DOCKER, KAFKA),
        uncertainties=(PYTHON,),
        dropped=0,
    )


def test_items_that_cite_nothing_in_the_breakdown_are_dropped_and_counted() -> None:
    draft = _draft(
        strengths=(
            DraftItem("sql", "education"),
            DraftItem("kubernetes", "experience_9"),  # invented skill and field
            DraftItem("sql", "no_such_field"),  # real skill, invented evidence
            DraftItem("git", "education"),  # real skill, another item's evidence
        ),
        uncertainties=(DraftItem("rust", "skill_7"),),
        gaps=(DOCKER, Gap("ten years of experience", "required"), Gap("kafka", "required")),
    )

    explanation = ground_explanation(draft, BREAKDOWN)

    assert explanation.dropped == 6
    assert explanation.strengths == (SQL, GIT)
    assert explanation.uncertainties == (PYTHON,)
    assert explanation.gaps == (DOCKER, KAFKA)


def test_the_lists_are_complete_even_when_the_model_omits_everything() -> None:
    """1.5: a missing Required_Skill is always listed; the model cannot hide it."""
    explanation = ground_explanation(ExplanationDraft(reason="It looks fine."), BREAKDOWN)

    assert explanation.strengths == BREAKDOWN.strengths
    assert explanation.gaps == BREAKDOWN.gaps
    assert explanation.uncertainties == BREAKDOWN.uncertainties
    assert explanation.dropped == 0


def test_the_model_may_reorder_items_but_not_change_them() -> None:
    draft = _draft(
        strengths=(DraftItem("GIT", "summary"), DraftItem("sql", "education")),
        gaps=(KAFKA,),
    )

    explanation = ground_explanation(draft, BREAKDOWN)

    assert explanation.strengths == (GIT, SQL)
    assert explanation.gaps == (KAFKA, DOCKER)  # the omitted gap is appended
    assert explanation.strengths[0].evidence.snippet == "Uses Git daily"  # the scorer's, verbatim


# --- explanation: reason ----------------------------------------------------------


def test_the_reason_is_trimmed_to_three_sentences() -> None:
    reason = "It fits. It works! It ships? It runs. It ends."

    explanation = ground_explanation(_draft(reason), BREAKDOWN)

    assert explanation.reason == "It fits. It works! It ships?"
    assert explanation.dropped == 0  # trimming is not dropping


@pytest.mark.parametrize(
    "invented",
    [
        "The candidate also knows Kubernetes.",  # a skill that is not in the breakdown
        "They have 7 years of experience.",  # a number that is not in the input
        "Graduated in 2019.",  # a date
        "Previously worked at Google.",  # an employer
        "Holds an AWS certification.",  # a skill and an all-capitals name
        "Speaks fluent German.",  # a capitalised name
        "Google hired them last year.",  # a name at the start of the sentence
        "Microsoft.",
    ],
)
def test_a_sentence_naming_something_absent_from_the_input_is_dropped(invented: str) -> None:
    explanation = ground_explanation(_draft(f"Shows sql in a project. {invented}"), BREAKDOWN)

    assert explanation.reason == "Shows sql in a project."
    assert explanation.dropped == 1


@pytest.mark.parametrize(
    "grounded",
    [
        "Scored 41 with 2 strengths and 2 gaps.",  # the score and counts are input
        "Missing docker; python is listed without context.",
        "The final project shows SQL.",  # capitalised, but it is in the evidence snippet
        "Stretch: needs docker.",  # a band label
        "مطابقة جزئية: ينقص docker.",
        "התאמה חלקית: חסר docker.",
    ],
)
def test_sentences_built_from_the_input_are_kept(grounded: str) -> None:
    explanation = ground_explanation(_draft(grounded), BREAKDOWN)

    assert explanation.reason == grounded and explanation.dropped == 0


def test_the_fallback_reason_is_used_when_no_sentence_survives() -> None:
    draft = _draft("Worked at Google. Knows Kubernetes. Has 12 years.")

    explanation = ground_explanation(draft, BREAKDOWN, fallback_reason="Stretch: needs docker.")
    without_fallback = ground_explanation(draft, BREAKDOWN)

    assert explanation.reason == "Stretch: needs docker." and explanation.dropped == 3
    assert without_fallback.reason == ""


def test_sentences_are_not_split_inside_a_skill_name() -> None:
    assert split_sentences("Knows node.js and .net well. Uses ci/cd daily!  Done؟ نعم.") == [
        "Knows node.js and .net well.",
        "Uses ci/cd daily!",
        "Done؟",
        "نعم.",
    ]
    assert split_sentences("   ") == []


async def test_the_stub_explanation_survives_grounding_untouched_in_every_language() -> None:
    for language in ("en", "ar", "he"):
        draft = await StubModelClient().explain(
            breakdown=BREAKDOWN, language=resolve_language(language)
        )

        explanation = ground_explanation(draft, BREAKDOWN)

        assert explanation.reason == draft.reason, language
        assert explanation.dropped == 0


def test_explanation_json_is_what_the_match_result_stores() -> None:
    stored = ground_explanation(_draft(), BREAKDOWN).to_json()

    assert set(stored) == {"reason", "strengths", "gaps", "uncertainties"}
    assert stored["strengths"][0] == {
        "requirement": "sql",
        "severity": "required",
        "evidence": {
            "kind": "fact",
            "key": "education",
            "snippet": "Final project: reports in SQL",
        },
    }
    assert stored["gaps"] == [
        {"requirement": "docker", "severity": "required"},
        {"requirement": "kafka", "severity": "nice_to_have"},
    ]


# --- guidance ---------------------------------------------------------------------

LISTED = EvidenceRef("fact", "skill_1", "Python")
PROFILE = ProfileFacts(
    evidence=(LISTED, EvidenceRef("fact", "education", "BSc; project in SQL")),
    listed_only=(ListedSkill("python", LISTED),),
    missing_sections=("summary",),
)
GAPS = [DOCKER, KAFKA]


def _tip(priority: int, kind: str, **fields: Any) -> GuidanceDraft:
    values = {"title": "A tip", "why": "Because it helps the reader.", **fields}
    return GuidanceDraft(priority=priority, kind=kind, **values)  # type: ignore[arg-type]


def test_grounded_tips_are_kept_with_their_reference() -> None:
    drafts = [
        _tip(3, "add_section", section="summary"),
        _tip(1, "gap_required", gap="Docker", title="Show docker if you have it"),
        _tip(2, "add_context", evidence_key="skill_1", title="Say where you used python"),
    ]

    items = ground_guidance(drafts, PROFILE, GAPS)

    assert [(i.priority, i.kind) for i in items] == [
        (1, "gap_required"),
        (2, "add_context"),
        (3, "add_section"),
    ]
    assert items[0].gap == "docker" and items[0].evidence is None
    assert items[1].evidence == LISTED
    assert items[2].section == "summary"
    assert all(item.why for item in items)


@pytest.mark.parametrize(
    "draft",
    [
        _tip(1, "gap_required", gap="kubernetes"),  # not a gap of this candidate
        _tip(1, "gap_required", gap="kafka"),  # a gap, but not a required one
        _tip(1, "gap_nice_to_have", gap="docker"),
        _tip(1, "add_context", evidence_key="experience_4"),  # no such field
        _tip(1, "add_section", section="hobbies"),  # not a missing section
        _tip(1, "gap_required"),  # refers to nothing
        _tip(1, "gap_required", gap="docker", why="   "),  # no reason given
        _tip(1, "gap_required", gap="docker", title=""),
        _tip(1, "gap_required", gap="docker", why="Add Kubernetes too."),  # invented skill
        _tip(1, "gap_required", gap="docker", why="You need 5 years of it."),  # invented number
        _tip(1, "gap_required", gap="docker", why="It is required at Google."),  # invented name
    ],
)
def test_ungrounded_tips_are_dropped(draft: GuidanceDraft) -> None:
    assert ground_guidance([draft], PROFILE, GAPS) == []


def test_at_most_seven_tips_and_priorities_are_renumbered() -> None:
    gaps = [Gap(f"skill-{i}", "required") for i in range(10)]
    drafts = [_tip(10 * (i + 1), "gap_required", gap=f"skill-{i}") for i in range(10)]

    items = ground_guidance(drafts, ProfileFacts(), gaps)

    assert [item.priority for item in items] == [1, 2, 3, 4, 5, 6, 7]
    assert [item.gap for item in items] == [f"skill-{i}" for i in range(7)]


async def test_the_stub_guidance_survives_grounding_in_every_language() -> None:
    for language in ("en", "ar", "he"):
        drafts = await StubModelClient().guide(
            profile=PROFILE, gaps=GAPS, language=resolve_language(language)
        )

        items = ground_guidance(drafts, PROFILE, GAPS)

        assert len(items) == len(drafts) == 4, language
        assert [item.title for item in items] == [draft.title for draft in drafts]


def test_guidance_json_shape() -> None:
    [item] = ground_guidance([_tip(1, "add_context", evidence_key="skill_1")], PROFILE, GAPS)

    assert item.to_json() == {
        "priority": 1,
        "kind": "add_context",
        "title": "A tip",
        "why": "Because it helps the reader.",
        "gap": None,
        "section": None,
        "evidence": {"kind": "fact", "key": "skill_1", "snippet": "Python"},
    }


# --- property P5 ------------------------------------------------------------------

_word = st.sampled_from(
    sorted(canonical_skills())
    + [
        "Google",
        "Microsoft",
        "AWS",
        "2019",
        "7",
        "years",
        "experience",
        "the",
        "candidate",
        "shows",
    ]
)
_sentence = st.lists(_word, min_size=1, max_size=6).map(lambda words: " ".join(words) + ".")
_item = st.builds(
    DraftItem,
    requirement=st.sampled_from(sorted(canonical_skills()) + ["salesforce"]),
    evidence_key=st.sampled_from(
        ["skill_1", "experience_2", "project_3", "summary", "note-0", "x"]
    ),
)


@settings(max_examples=200)
@given(
    _candidates(),
    _jobs(),
    st.lists(_sentence, max_size=6),
    st.lists(_item, max_size=6),
    st.lists(_item, max_size=6),
)
def test_p5_after_grounding_an_explanation_cites_only_the_input(
    candidate_and_notes: tuple[CandidateSnapshot, NotesRead],
    job: JobSnapshot,
    sentences: list[str],
    strengths: list[DraftItem],
    uncertainties: list[DraftItem],
) -> None:
    candidate, notes = candidate_and_notes
    breakdown = score(candidate, job, notes, BandThresholds(70, 50))
    draft = ExplanationDraft(
        reason=" ".join(sentences),
        strengths=tuple(strengths),
        gaps=tuple(Gap(item.requirement, "required") for item in uncertainties),
        uncertainties=tuple(uncertainties),
    )

    explanation = ground_explanation(draft, breakdown)

    # The lists are exactly the scorer's: nothing added, nothing lost.
    assert sorted(explanation.strengths, key=repr) == sorted(breakdown.strengths, key=repr)
    assert sorted(explanation.uncertainties, key=repr) == sorted(breakdown.uncertainties, key=repr)
    assert sorted(explanation.gaps, key=repr) == sorted(breakdown.gaps, key=repr)
    # Every cited key exists in the breakdown.
    keys = {s.evidence.key for s in breakdown.strengths} | {
        u.evidence.key for u in breakdown.uncertainties
    }
    assert {s.evidence.key for s in explanation.strengths} <= keys
    assert {u.evidence.key for u in explanation.uncertainties} <= keys
    # The reason is at most three sentences and names no skill the input lacks.
    kept = split_sentences(explanation.reason)
    assert len(kept) <= 3
    requirements = [item.requirement for item in breakdown.strengths]
    requirements += [item.requirement for item in breakdown.uncertainties]
    requirements += [gap.requirement for gap in breakdown.gaps]
    snippets = [item.evidence.snippet for item in breakdown.strengths]
    snippets += [item.evidence.snippet for item in breakdown.uncertainties]
    allowed = {normalize(r) for r in requirements} | {
        item.skill for item in find_skills({}, " ".join(requirements + snippets))
    }
    assert {item.skill for item in find_skills({}, explanation.reason)} <= allowed
    assert "Google" not in explanation.reason or "google" in " ".join(snippets).casefold()
