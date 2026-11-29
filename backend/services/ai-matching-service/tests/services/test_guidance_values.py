"""What guidance is built from: the pure helpers and the self shape (task 11)."""

from collections import Counter
from datetime import UTC, datetime
from typing import Any

import pytest

from app.models import CandidateSnapshot
from app.schemas.matching import CvGuidanceSelf, is_self_safe
from app.services.grounding import GuidanceItem
from app.services.guidance import (
    GENERAL_GAP_LIMIT,
    CvGuidanceView,
    build_profile_facts,
    distinct,
    for_job,
    general_gaps,
    missing_sections,
)
from app.services.matching import JobSummary
from app.services.scorer import EvidenceRef, Gap

NOW = datetime(2026, 11, 13, tzinfo=UTC)


def _candidate(facts: dict[str, Any] | None = None, **profile: Any) -> CandidateSnapshot:
    fields: dict[str, Any] = {
        "full_name": "Dana Example",
        "location": "Haifa",
        "key_skills": ["Python"],
        "desired_title": "Backend Developer",
        "summary": "Builds APIs with FastAPI.",
    }
    fields.update(profile)
    return CandidateSnapshot(
        record_id="rec-1",
        account_identifier="acc-1",
        lifecycle_state="Approved_Active",
        eligible=True,
        facts_version_id="facts-v1",
        profile=fields,
        facts=facts if facts is not None else {"skill_1": "Docker", "skill_2": "SQL"},
        skills=[],
        search_text="",
        embedding=None,
        notes_fingerprint="none",
        synced_at=NOW,
    )


# --- profile facts ---------------------------------------------------------------


def test_profile_facts_cite_the_candidates_own_fields_only() -> None:
    profile = build_profile_facts(_candidate())

    assert [(ref.kind, ref.key) for ref in profile.evidence] == [
        ("fact", "skill_1"),
        ("fact", "skill_2"),
        ("profile", "key_skills"),
        ("profile", "desired_title"),
        ("profile", "summary"),
    ]
    # No name, no location, and no note can be cited in a tip.
    assert all(ref.kind in ("fact", "profile") for ref in profile.evidence)
    assert "Dana" not in str(profile) and "Haifa" not in str(profile)


def test_listed_only_skills_are_those_with_no_context_anywhere() -> None:
    candidate = _candidate(
        {"skill_1": "Docker", "skill_2": "SQL", "experience_1": "Reports in SQL"},
        key_skills=["Python", "git"],
    )

    profile = build_profile_facts(candidate)

    # sql is shown in practice, fastapi in the summary: neither is listed-only.
    assert [item.skill for item in profile.listed_only] == ["docker", "git", "python"]
    assert profile.listed_only[0].evidence == EvidenceRef("fact", "skill_1", "Docker")
    assert profile.listed_only[2].evidence.kind == "profile"


def test_the_skills_given_first_lead_the_listed_only_list() -> None:
    candidate = _candidate(key_skills=["Python", "git"])

    profile = build_profile_facts(candidate, first=["sql", "kafka", "python"])

    assert [item.skill for item in profile.listed_only] == ["sql", "python", "docker", "git"]


@pytest.mark.parametrize(
    ("facts", "summary", "missing"),
    [
        # An extraction with only a name and skills says nothing about sections.
        ({"full_name": "Dana", "skill_1": "Python"}, "A summary.", ()),
        ({"full_name": "Dana", "skill_1": "Python"}, None, ("summary",)),
        ({"skill_1": "Python"}, "  ", ("summary",)),
        ({"education": "BSc"}, "A summary.", ("projects", "experience")),
        ({"experience_1": "Developer"}, "A summary.", ("education", "projects")),
        (
            {"education": "BSc", "project_1": "App", "work_experience": "Developer"},
            "A summary.",
            (),
        ),
        ({"volunteering": "Tutor", "course_1": "SQL"}, None, ("summary", "projects")),
    ],
)
def test_missing_sections(
    facts: dict[str, Any], summary: str | None, missing: tuple[str, ...]
) -> None:
    assert missing_sections(_candidate(facts, summary=summary)) == missing


# --- general gaps ----------------------------------------------------------------


def test_general_gaps_are_the_most_requested_skills_the_candidate_lacks() -> None:
    demand = Counter({"python": 5, "docker": 4, "kubernetes": 4, "sql": 3, "go": 2, "aws": 1})

    gaps = general_gaps(_candidate(), demand)

    # python, docker and sql are in the profile; ties break by name.
    assert gaps == [Gap("kubernetes", "required"), Gap("go", "required"), Gap("aws", "required")]
    assert len(gaps) <= GENERAL_GAP_LIMIT


def test_general_gaps_are_empty_without_open_jobs_or_when_nothing_is_missing() -> None:
    assert general_gaps(_candidate(), Counter()) == []
    assert general_gaps(_candidate(), Counter({"python": 3, "sql": 1})) == []


# --- self shape ------------------------------------------------------------------


def test_guidance_self_shape_is_candidate_safe() -> None:
    view = CvGuidanceView(
        job=JobSummary("job-1", "Backend Engineer", "Acme (invented)", "Haifa", "hybrid", "Open"),
        items=[
            {
                "priority": 1,
                "title": "Show docker if you have it",
                "why": "docker is a required skill for this job.",
                "evidence": None,
            },
            {
                "priority": 2,
                "title": "Say where you used python",
                "why": "python appears only in your skills list.",
                "evidence": {"kind": "profile", "key": "key_skills", "snippet": "Python"},
            },
        ],
        stale=False,
    )

    payload = CvGuidanceSelf.model_validate(view).model_dump(mode="json")

    assert set(payload) == {"job", "items", "stale"}
    assert [set(item) for item in payload["items"]] == [
        {"priority", "title", "why", "evidence"}
    ] * 2
    assert payload["items"][0]["evidence"] is None
    assert is_self_safe(payload)
    assert CvGuidanceSelf.model_validate(CvGuidanceView(None, [], True)).model_dump() == {
        "job": None,
        "items": [],
        "stale": True,
    }


# --- one job's tips (issue #82) ----------------------------------------------------


def test_for_job_keeps_only_that_jobs_listed_skills_and_no_sections() -> None:
    profile = build_profile_facts(
        _candidate(facts={"skill_1": "Docker", "skill_2": "SQL"}, summary=None)
    )
    assert profile.missing_sections and {i.skill for i in profile.listed_only} >= {"docker"}

    narrowed = for_job(profile, ["sql"])

    assert [item.skill for item in narrowed.listed_only] == ["sql"]
    assert narrowed.missing_sections == ()
    assert narrowed.evidence == profile.evidence


def test_distinct_drops_repeats_and_renumbers() -> None:
    ref = EvidenceRef("profile", "key_skills", "Python")
    items = [
        GuidanceItem(1, "gap_required", "Learn Terraform", "Asked for.", gap="terraform"),
        GuidanceItem(2, "gap_required", "Show Terraform", "Asked for.", gap="terraform"),
        GuidanceItem(3, "add_context", "Describe  python work", "Why.", evidence=ref),
        GuidanceItem(4, "add_section", "describe python work", "Why.", section="projects"),
        GuidanceItem(5, "add_section", "Add a summary", "Why.", section="summary"),
    ]

    kept = distinct(items)

    assert [(i.priority, i.title) for i in kept] == [
        (1, "Learn Terraform"),
        (2, "Describe  python work"),
        (3, "Add a summary"),
    ]
