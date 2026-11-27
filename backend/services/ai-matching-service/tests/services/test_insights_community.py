"""Community_Insights hiding and ordering, no database (skill-gap-insights task 3.5).

Requirements 4.2, 4.3, 4.4 and 4.7: small Candidate counts leave the service with
no value, the order never reveals a hidden value, and the payload carries counts
only.
"""

import json
from datetime import UTC, datetime

import pytest

from app.models import CommunitySkillStat, InsightsRun, JobSnapshot
from app.schemas.insights import CommunityInsightsOut
from app.services.insights.community import (
    CommunityCount,
    CommunityInsightsView,
    build_community,
    hide_small,
    job_requirements,
)

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
RUN = InsightsRun(computed_at=NOW, open_jobs=41, eligible_candidates=67)


def _stat(
    skill: str,
    required_gap: int = 0,
    *,
    any_gap: int | None = None,
    have: int = 0,
    jobs_required: int = 1,
    jobs_nice: int = 0,
) -> CommunitySkillStat:
    return CommunitySkillStat(
        skill=skill,
        jobs_required=jobs_required,
        jobs_nice_to_have=jobs_nice,
        candidates_required_gap=required_gap,
        candidates_any_gap=required_gap if any_gap is None else any_gap,
        candidates_have=have,
    )


def _view(
    *stats: CommunitySkillStat, threshold: int = 5, run: InsightsRun | None = RUN
) -> CommunityInsightsView:
    return build_community(stats, run, threshold=threshold, updating=False, language="en")


# --- hiding (4.4) ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("count", "shown"),
    [
        (0, CommunityCount(value=0)),
        (1, CommunityCount(value=None, below_threshold=True)),
        (4, CommunityCount(value=None, below_threshold=True)),
        (5, CommunityCount(value=5)),
        (250, CommunityCount(value=250)),
    ],
)
def test_counts_from_one_to_below_the_threshold_are_hidden(
    count: int, shown: CommunityCount
) -> None:
    assert hide_small(count, 5) == shown


def test_a_threshold_of_one_hides_nothing() -> None:
    assert hide_small(1, 1) == CommunityCount(value=1)


def test_every_candidate_count_is_hidden_but_job_counts_never_are() -> None:
    view = build_community(
        [_stat("go", 3, any_gap=4, have=2, jobs_required=2, jobs_nice=1)],
        RUN,
        threshold=5,
        updating=False,
        language="en",
    )

    go = view.skills[0]
    hidden = CommunityCount(value=None, below_threshold=True)
    assert (go.candidates_required_gap, go.candidates_any_gap, go.candidates_have) == (
        hidden,
        hidden,
        hidden,
    )
    assert (go.jobs_required, go.jobs_nice_to_have) == (2, 1)


def test_a_hidden_value_is_absent_from_the_serialized_payload() -> None:
    view = build_community(
        [_stat("go", 3, any_gap=0, have=7, jobs_required=11, jobs_nice=13)],
        RUN,
        threshold=5,
        updating=True,
        language="en",
    )

    payload = json.loads(CommunityInsightsOut.model_validate(view).model_dump_json())

    (go,) = payload["skills"]
    assert go["candidates_required_gap"] == {"value": None, "below_threshold": True}
    assert go["candidates_any_gap"] == {"value": 0, "below_threshold": False}
    assert go["candidates_have"] == {"value": 7, "below_threshold": False}
    # The exact 3 appears nowhere: every number in the payload is accounted for.
    numbers = [go["jobs_required"], go["jobs_nice_to_have"], 0, 7, 41, 67, 5]
    assert sorted(_numbers(payload)) == sorted(numbers)


def _numbers(value: object) -> list[int]:
    if isinstance(value, bool):
        return []
    if isinstance(value, int):
        return [value]
    if isinstance(value, dict):
        return [n for item in value.values() for n in _numbers(item)]
    if isinstance(value, list):
        return [n for item in value for n in _numbers(item)]
    return []


def test_the_payload_has_counts_only_and_no_candidate_field() -> None:
    payload = CommunityInsightsOut.model_validate(_view(_stat("go", 9))).model_dump()

    assert set(payload) == {
        "skills",
        "open_jobs",
        "eligible_candidates",
        "computed_at",
        "updating",
        "small_group_threshold",
    }
    assert set(payload["skills"][0]) == {
        "skill",
        "label",
        "jobs_required",
        "jobs_nice_to_have",
        "candidates_required_gap",
        "candidates_any_gap",
        "candidates_have",
    }


# --- order (4.2) -------------------------------------------------------------------


def test_default_order_is_exact_counts_highest_first_then_hidden_then_zero() -> None:
    view = _view(
        # 0 ranks below a hidden count even with more Jobs behind it.
        _stat("zero", 0, jobs_required=9),
        _stat("hidden", 2, jobs_required=1),
        _stat("five", 5),
        _stat("twelve", 12),
        _stat("seven", 7),
    )

    assert [skill.skill for skill in view.skills] == ["twelve", "seven", "five", "hidden", "zero"]


def test_hidden_counts_are_never_ordered_by_their_value() -> None:
    # "aaa" has the smaller hidden value; the order follows Job counts, then the token.
    view = _view(
        _stat("zzz", 4, jobs_required=1),
        _stat("aaa", 1, jobs_required=1),
        _stat("mmm", 1, jobs_required=3),
    )

    assert [skill.skill for skill in view.skills] == ["mmm", "aaa", "zzz"]


def test_ties_fall_back_to_required_jobs_then_nice_jobs_then_token() -> None:
    view = _view(
        _stat("b", 6, jobs_required=1, jobs_nice=2),
        _stat("a", 6, jobs_required=1, jobs_nice=2),
        _stat("c", 6, jobs_required=1, jobs_nice=5),
        _stat("d", 6, jobs_required=4),
    )

    assert [skill.skill for skill in view.skills] == ["d", "c", "a", "b"]


# --- totals, labels and the empty view (4.7, 3.3) ----------------------------------


def test_the_view_carries_what_it_was_built_from() -> None:
    view = build_community([], RUN, threshold=3, updating=True, language="en")

    assert (view.open_jobs, view.eligible_candidates, view.computed_at) == (41, 67, NOW)
    assert (view.updating, view.small_group_threshold) == (True, 3)


def test_before_the_first_refresh_the_view_is_empty() -> None:
    view = build_community([], None, threshold=5, updating=False, language="en")

    assert (view.skills, view.open_jobs, view.eligible_candidates, view.computed_at) == (
        [],
        0,
        0,
        None,
    )


def test_labels_follow_the_language_and_unknown_tokens_stay_as_written() -> None:
    stats = [_stat("machine learning", 6), _stat("rust", 6)]

    arabic = build_community(stats, RUN, threshold=5, updating=False, language="ar")
    english = build_community(stats, RUN, threshold=5, updating=False, language="en")

    assert {s.skill: s.label for s in english.skills}["machine learning"] == "Machine learning"
    assert {s.skill: s.label for s in arabic.skills}["machine learning"] == "تعلم الآلة"
    assert {s.skill: s.label for s in arabic.skills}["rust"] == "rust"


# --- Job counts follow the scorer's rule (4.1) -------------------------------------


def test_job_requirements_count_each_job_once_and_required_wins() -> None:
    def job(required: list[str], nice: list[str]) -> JobSnapshot:
        return JobSnapshot(required_skills=required, nice_to_have_skills=nice)

    required, nice = job_requirements(
        [
            job(["python", "Python", "go"], ["python", "java"]),
            job(["java"], ["go", "go"]),
            job([], []),
        ]
    )

    assert dict(required) == {"python": 1, "go": 1, "java": 1}
    assert dict(nice) == {"java": 1, "go": 1}
