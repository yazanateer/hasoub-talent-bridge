"""Skill_Insights for one Candidate, without a database (skill-gap-insights task 3.2)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.core.config import BandThresholds
from app.models import Band, CourseLink, JobSnapshot, MatchResult
from app.schemas.insights import NotApprovedOut, NotConfirmedOut, SkillInsightsSelf
from app.schemas.matching import is_self_safe, self_checked
from app.services.errors import Forbidden
from app.services.insights.candidate import (
    NotApproved,
    SkillInsightService,
    build_insights,
    gap_tokens,
)
from app.services.insights.course_links import CourseLinkService
from app.services.matching import NotConfirmed
from app.services.session import Role, Session

NOW = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
BANDS = BandThresholds(recommended_min=70, possible_min=50)
NO_LINKS: dict[str, list[CourseLink]] = {}


def _job(job_id: str, required: list[str], nice: list[str] | None = None) -> JobSnapshot:
    return JobSnapshot(
        job_id=job_id,
        version=1,
        status="Open",
        title=f"Title {job_id}",
        company_name="Acme (invented)",
        location="Haifa",
        remote="hybrid",
        description="Build services.",
        required_skills=required,
        nice_to_have_skills=nice or [],
        embedding=None,
        synced_at=NOW,
    )


def _components(required: float, nice: float = 0.0) -> dict[str, float]:
    return {"required": required, "nice_to_have": nice, "semantic": 0.0, "evidence": 0.0}


def _result(
    job: JobSnapshot,
    gaps: list[tuple[str, str]],
    *,
    score: int,
    band: Band,
    components: dict[str, Any] | None = None,
    stale: bool = False,
    computed_at: datetime = NOW,
) -> tuple[MatchResult, JobSnapshot]:
    result = MatchResult(
        id=uuid.uuid4(),
        record_id="rec-self",
        job_id=job.job_id,
        score=score,
        band=band,
        explanation={
            "strengths": [],
            "gaps": [{"requirement": token, "severity": severity} for token, severity in gaps],
            "uncertainties": [],
        },
        components=components if components is not None else _components(float(score)),
        facts_version_id="v1",
        job_version=1,
        notes_fingerprint="none",
        stale=stale,
        computed_at=computed_at,
    )
    return result, job


def _link(skill: str, title: str) -> CourseLink:
    return CourseLink(
        id=uuid.uuid4(),
        skill=skill,
        title=title,
        url=f"https://hasoub.example.org/{skill}",
        created_at=NOW,
        updated_at=NOW,
        actor_account_identifier="acc-admin-1",
    )


def _build(rows: list[tuple[MatchResult, JobSnapshot]], **kwargs: Any) -> Any:
    return build_insights(
        rows,
        bands=kwargs.pop("bands", BANDS),
        links=kwargs.pop("links", NO_LINKS),
        language=kwargs.pop("language", "en"),
    )


# --- grouping, counts and ordering (1.1, 1.2) ---------------------------------


def test_gaps_are_grouped_by_skill_with_required_and_nice_to_have_counted_apart() -> None:
    a = _job("job-a", ["python", "sql"], ["docker"])
    b = _job("job-b", ["python"])
    c = _job("job-c", ["docker"])
    rows = [
        _result(
            a, [("python", "required"), ("docker", "nice_to_have")], score=40, band=Band.STRETCH
        ),
        _result(b, [("python", "required")], score=0, band=Band.STRETCH),
        _result(c, [("docker", "required")], score=0, band=Band.STRETCH),
    ]

    view = _build(rows)

    counts = {gap.skill: (gap.required_jobs, gap.nice_to_have_jobs) for gap in view.skills}
    assert counts == {"python": (2, 0), "docker": (1, 1)}
    assert [gap.skill for gap in view.skills] == ["python", "docker"]
    assert [lift.job.job_id for lift in view.skills[0].jobs] == ["job-a", "job-b"]


def test_ties_on_required_count_order_by_total_then_by_token() -> None:
    jobs = [_job(f"job-{i}", ["aws", "git", "react"], ["sql"]) for i in range(3)]
    rows = [
        _result(
            jobs[0], [("react", "required"), ("sql", "nice_to_have")], score=10, band=Band.STRETCH
        ),
        _result(jobs[1], [("aws", "required"), ("git", "required")], score=10, band=Band.STRETCH),
        _result(jobs[2], [("react", "required"), ("aws", "required")], score=10, band=Band.STRETCH),
    ]

    view = _build(rows)

    # aws and react: 2 required each, 2 total each, so by token; git 1 required; sql 0.
    assert [gap.skill for gap in view.skills] == ["aws", "react", "git", "sql"]


def test_a_skill_asked_only_as_nice_to_have_ranks_by_its_total() -> None:
    jobs = [_job(f"job-{i}", ["git"], ["docker", "aws"]) for i in range(2)]
    rows = [
        _result(
            jobs[0],
            [("docker", "nice_to_have"), ("aws", "nice_to_have")],
            score=60,
            band=Band.POSSIBLE_FIT,
        ),
        _result(jobs[1], [("docker", "nice_to_have")], score=60, band=Band.POSSIBLE_FIT),
    ]

    assert [gap.skill for gap in _build(rows).skills] == ["docker", "aws"]


def test_within_a_skill_required_jobs_come_first_then_the_best_score() -> None:
    rows = [
        _result(
            _job("job-1", ["git"], ["python"]),
            [("python", "nice_to_have")],
            score=90,
            band=Band.RECOMMENDED,
        ),
        _result(_job("job-2", ["python"]), [("python", "required")], score=30, band=Band.STRETCH),
        _result(
            _job("job-3", ["python"]), [("python", "required")], score=55, band=Band.POSSIBLE_FIT
        ),
    ]

    jobs = _build(rows).skills[0].jobs
    assert [(lift.job.job_id, lift.severity) for lift in jobs] == [
        ("job-3", "required"),
        ("job-2", "required"),
        ("job-1", "nice_to_have"),
    ]


def test_a_repeated_gap_counts_once_and_an_unknown_severity_is_skipped() -> None:
    rows = [
        _result(
            _job("job-1", ["python"]),
            [("python", "required"), ("python", "required"), ("rust", "optional")],
            score=0,
            band=Band.STRETCH,
        )
    ]

    view = _build(rows)

    assert [(gap.skill, gap.required_jobs, len(gap.jobs)) for gap in view.skills] == [
        ("python", 1, 1)
    ]


# --- estimates (2.1, 2.2, 2.4) --------------------------------------------------


def test_each_job_carries_its_band_if_the_skill_were_shown_and_the_lift_counts_rises() -> None:
    # Two required skills: showing one adds (55 + 15) / 2 = 35 points.
    rises = _job("job-rise", ["python", "sql"])
    stays = _job("job-stay", ["python", "sql"])
    rows = [
        _result(
            rises,
            [("python", "required")],
            score=20,
            band=Band.STRETCH,
            components=_components(20.0),
        ),
        _result(
            stays, [("python", "required")], score=5, band=Band.STRETCH, components=_components(5.0)
        ),
    ]

    gap = _build(rows).skills[0]

    by_job = {lift.job.job_id: (lift.band, lift.band_if_shown) for lift in gap.jobs}
    assert by_job == {
        "job-rise": (Band.STRETCH, Band.POSSIBLE_FIT),
        "job-stay": (Band.STRETCH, Band.STRETCH),
    }
    assert gap.band_lift == 1


def test_custom_band_floors_are_used_for_the_estimate() -> None:
    rows = [
        _result(
            _job("job-1", ["python", "sql"]),
            [("python", "required")],
            score=20,
            band=Band.STRETCH,
            components=_components(20.0),
        )
    ]

    gap = _build(rows, bands=BandThresholds(recommended_min=90, possible_min=80)).skills[0]

    assert gap.jobs[0].band_if_shown is Band.STRETCH
    assert gap.band_lift == 0


def test_without_an_estimate_for_any_job_the_lift_is_unavailable_but_counts_stay() -> None:
    known = _job("job-known", ["python", "sql"])
    broken = _job("job-broken", ["python"])
    rows = [
        _result(
            known,
            [("python", "required")],
            score=20,
            band=Band.STRETCH,
            components=_components(20.0),
        ),
        _result(broken, [("python", "required")], score=0, band=Band.STRETCH, components={}),
    ]

    gap = _build(rows).skills[0]

    assert gap.band_lift is None
    assert (gap.required_jobs, gap.nice_to_have_jobs) == (2, 0)
    assert {lift.job.job_id: lift.band_if_shown for lift in gap.jobs} == {
        "job-known": Band.POSSIBLE_FIT,
        "job-broken": None,
    }


# --- freshness and the empty case (1.4, 1.7, 6.3) -------------------------------


def test_the_view_tells_how_many_jobs_and_when_and_whether_it_is_updating() -> None:
    rows = [
        _result(
            _job("job-1", ["python"]),
            [("python", "required")],
            score=0,
            band=Band.STRETCH,
            computed_at=NOW,
        ),
        _result(
            _job("job-2", ["sql"]),
            [],
            score=100,
            band=Band.RECOMMENDED,
            computed_at=NOW + timedelta(hours=2),
            stale=True,
        ),
    ]

    view = _build(rows)

    assert (view.open_jobs, view.computed_at, view.updating) == (2, NOW + timedelta(hours=2), True)
    assert _build(rows[:1]).updating is False


def test_no_gap_gives_an_empty_list_and_no_results_give_no_time() -> None:
    full = _build([_result(_job("job-1", ["python"]), [], score=100, band=Band.RECOMMENDED)])
    nothing = _build([])

    assert (full.skills, full.open_jobs, full.computed_at) == ([], 1, NOW)
    assert (nothing.skills, nothing.open_jobs, nothing.computed_at, nothing.updating) == (
        [],
        0,
        None,
        False,
    )


# --- names and course links (3.3, 3.4, 5.1, 5.4) ---------------------------------


def test_labels_follow_the_language_and_an_unknown_skill_keeps_its_own_name() -> None:
    rows = [
        _result(
            _job("job-1", ["machine learning", "salesforce", "sales force"]),
            [
                ("machine learning", "required"),
                ("salesforce", "required"),
                ("sales force", "required"),
            ],
            score=0,
            band=Band.STRETCH,
        )
    ]

    for language, expected in (
        ("en", "Machine learning"),
        ("ar", "تعلم الآلة"),
        ("he", "למידת מכונה"),
    ):
        labels = {gap.skill: gap.label for gap in _build(rows, language=language).skills}
        assert labels["machine learning"].casefold() == expected.casefold()
        # Never renamed or merged by a guess (3.4).
        assert labels["salesforce"] == "salesforce"
        assert labels["sales force"] == "sales force"


def test_course_links_appear_only_next_to_their_own_skill() -> None:
    rows = [
        _result(
            _job("job-1", ["python", "sql"]),
            [("python", "required"), ("sql", "required")],
            score=0,
            band=Band.STRETCH,
        )
    ]
    first, second = _link("python", "Python 1"), _link("python", "Python 2")

    view = _build(rows, links={"python": [first, second], "docker": [_link("docker", "Docker")]})

    links = {gap.skill: [link.title for link in gap.course_links] for gap in view.skills}
    assert links == {"python": ["Python 1", "Python 2"], "sql": []}
    assert gap_tokens(rows) == {"python", "sql"}


# --- the Candidate shapes and their privacy check (1.8, 6.6) -----------------------


def test_the_view_serialises_to_the_self_shape_and_passes_the_privacy_check() -> None:
    rows = [
        _result(
            _job("job-1", ["python", "sql"]),
            [("python", "required")],
            score=20,
            band=Band.STRETCH,
            components=_components(20.0),
        )
    ]
    view = _build(rows, links={"python": [_link("python", "Python 1")]})

    payload = self_checked(SkillInsightsSelf.model_validate(view))
    dumped = payload.model_dump(mode="json")

    assert dumped["status"] == "ok"
    gap = dumped["skills"][0]
    assert set(gap) == {
        "skill",
        "label",
        "required_jobs",
        "nice_to_have_jobs",
        "band_lift",
        "jobs",
        "course_links",
    }
    assert set(gap["jobs"][0]) == {"job", "severity", "score", "band", "band_if_shown"}
    assert gap["jobs"][0]["band_if_shown"] == "Possible_Fit"
    assert set(gap["course_links"][0]) == {"id", "skill", "title", "url"}
    assert gap["course_links"][0]["url"].startswith("https://hasoub.example.org/python")
    # No score breakdown, no record id, no other Candidate, no rank.
    text = str(dumped)
    for word in ("components", "record_id", "rec-self", "full_name", "rank", "position", "acc-"):
        assert word not in text
    assert is_self_safe(dumped)


def test_the_not_approved_and_not_confirmed_answers_have_their_shapes() -> None:
    assert NotApprovedOut.model_validate(NotApproved()).model_dump() == {"status": "not_approved"}
    assert NotConfirmedOut.model_validate(NotConfirmed()).model_dump() == {
        "status": "cv_not_confirmed"
    }


class _NoDatabase:
    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the database must not be touched ({name})")


@pytest.mark.parametrize("role", [Role.HL_ADMIN, Role.REFERRER])
async def test_only_a_candidate_has_skill_insights_and_nothing_is_read_first(role: Role) -> None:
    db: Any = _NoDatabase()
    service = SkillInsightService(db, BANDS, CourseLinkService(db))

    with pytest.raises(Forbidden):
        await service.for_self(session=Session(account_identifier="acc-1", role=role))
