"""GuidanceService against a real database (rolled back per test) with fake peers."""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BandThresholds
from app.models import CvGuidance
from app.schemas.matching import CvGuidanceSelf, is_self_safe
from app.services.errors import Forbidden, NotFound
from app.services.guidance import CvGuidanceView, GuidanceService
from app.services.invocations import LoggedModelClient
from app.services.matching import NotConfirmed
from app.services.model_client import LANGUAGES
from app.services.session import Role, Session
from tests.conftest import requires_db
from tests.services.test_matching_service import Env as MatchEnv
from tests.services.test_matching_service import _NullSink, _session
from tests.services.test_snapshot_values import _job

pytestmark = [pytest.mark.integration, requires_db]


class Env(MatchEnv):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db)
        self.guidance = GuidanceService(
            db,
            model=LoggedModelClient(self.model, _NullSink()),
            bands=BandThresholds(recommended_min=70, possible_min=50),
            clock=self._tick,
        )

    async def rows(self, record_id: str) -> int:
        return int(
            await self.db.scalar(
                select(func.count())
                .select_from(CvGuidance)
                .where(CvGuidance.record_id == record_id)
            )
            or 0
        )


@pytest.fixture
def env(db_session: AsyncSession) -> Env:
    return Env(db_session)


def _items(row: CvGuidance, language: str = "en") -> list[dict[str, Any]]:
    return next(pack["items"] for pack in row.items if pack["language"] == language)


# The default profile: python and k8s listed, fastapi in the summary, docker a
# listed fact, sql shown in an education project.
JOB = {"required_skills": ["sql", "terraform", "python"], "nice_to_have_skills": ["kafka"]}


# --- compute ---------------------------------------------------------------------


async def test_job_guidance_leads_with_that_jobs_required_gaps(env: Env) -> None:
    """3.4"""
    record_id = await env.candidate()
    job_id = await env.job(**JOB)

    row = await env.guidance.compute(record_id=record_id, job_id=job_id)

    assert row is not None and row.job_id == job_id and row.stale is False
    assert (row.facts_version_id, row.job_version) == ("facts-v1", 3)
    items = _items(row)
    assert [(i["priority"], i["kind"]) for i in items[:2]] == [
        (1, "gap_required"),
        (2, "add_context"),
    ]
    assert items[0]["gap"] == "terraform"
    # python is the job's uncertainty, so it leads the listed-only tips.
    assert "python" in items[1]["title"] and items[1]["evidence"]["key"] == "key_skills"
    assert [i["gap"] for i in items if i["kind"] == "gap_nice_to_have"] == ["kafka"]


async def test_job_guidance_holds_only_what_is_particular_to_that_job(env: Env) -> None:
    """Issue #82: each job repeated the general tips (missing sections, every
    listed-only skill); a job's tips now add only that job's own advice."""
    record_id = await env.candidate(summary=None)
    job_id = await env.job(**JOB)

    general = await env.guidance.compute(record_id=record_id, job_id=None)
    for_job = await env.guidance.compute(record_id=record_id, job_id=job_id)

    assert general is not None and for_job is not None
    general_items, job_items = _items(general), _items(for_job)
    # The general guidance keeps the missing summary and every listed-only skill.
    assert any(i["kind"] == "add_section" for i in general_items)
    assert any("docker" in i["title"] for i in general_items if i["kind"] == "add_context")
    # The job's: its gaps and the one listed-only skill it asks for, nothing else.
    assert {i["kind"] for i in job_items} == {"gap_required", "add_context", "gap_nice_to_have"}
    assert [i["title"] for i in job_items if i["kind"] == "add_context"] == [
        i["title"] for i in general_items if i["kind"] == "add_context" and "python" in i["title"]
    ]
    for language in LANGUAGES:
        titles = [i["title"] for i in _items(for_job, language)]
        assert len(titles) == len(set(titles))


async def test_guidance_has_at_most_seven_tips_each_with_a_reason_in_every_language(
    env: Env,
) -> None:
    """3.3, 2.5"""
    record_id = await env.candidate(summary=None)
    job_id = await env.job(
        required_skills=["go", "rust", "kafka", "terraform", "aws", "azure", "gcp", "redis"],
        nice_to_have_skills=["spark"],
    )

    row = await env.guidance.compute(record_id=record_id, job_id=job_id)

    assert row is not None
    assert [pack["language"] for pack in row.items] == list(LANGUAGES)
    for language in LANGUAGES:
        items = _items(row, language)
        assert 1 <= len(items) <= 7
        assert [item["priority"] for item in items] == list(range(1, len(items) + 1))
        assert all(item["title"].strip() and item["why"].strip() for item in items)
    assert _items(row, "en")[0]["title"] != _items(row, "he")[0]["title"]


async def test_general_guidance_uses_what_open_jobs_ask_for(env: Env) -> None:
    record_id = await env.candidate()
    await env.job(required_skills=["terraform", "sql"])
    await env.job(required_skills=["terraform", "go"])
    await env.job(required_skills=["go"], status="Closed")  # not open: not counted

    row = await env.guidance.compute(record_id=record_id, job_id=None)

    assert row is not None and row.job_id is None and row.job_version is None
    gaps = [item["gap"] for item in _items(row) if item["kind"] == "gap_required"]
    assert gaps[0] == "terraform"  # asked for by two open jobs
    assert "sql" not in gaps  # the candidate shows it
    assert await env.rows(record_id) == 1


async def test_guidance_is_not_recomputed_while_it_is_current(env: Env) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**JOB)
    first = await env.guidance.compute(record_id=record_id, job_id=job_id)
    general = await env.guidance.compute(record_id=record_id, job_id=None)
    calls = env.model.calls
    assert first is not None and general is not None

    again = await env.guidance.compute(record_id=record_id, job_id=job_id)
    general_again = await env.guidance.compute(record_id=record_id, job_id=None)

    assert again is not None and again.computed_at == first.computed_at
    assert general_again is not None and general_again.computed_at == general.computed_at
    assert env.model.calls == calls and await env.rows(record_id) == 2


async def test_guidance_is_recomputed_after_the_job_or_the_facts_changed(env: Env) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**JOB)
    first = await env.guidance.compute(record_id=record_id, job_id=job_id)
    assert first is not None
    first_computed = first.computed_at

    env.jobs.jobs[job_id] = _job(job_id=job_id, version=4, required_skills=["go"])
    await env.sync.sync_job(job_id)  # marks the job's guidance Stale
    second = await env.guidance.compute(record_id=record_id, job_id=job_id)

    assert second is not None and second.job_version == 4 and second.stale is False
    assert second.computed_at > first_computed
    assert _items(second)[0]["gap"] == "go"
    assert await env.rows(record_id) == 1


@pytest.mark.parametrize("candidate_kwargs", [{"facts": None}, {"lifecycle_state": "Declined"}])
async def test_no_guidance_without_confirmed_facts_or_for_a_declined_record(
    env: Env, candidate_kwargs: dict[str, Any]
) -> None:
    record_id = await env.candidate(**candidate_kwargs)

    assert await env.guidance.compute(record_id=record_id, job_id=None) is None
    assert await env.rows(record_id) == 0 and env.model.calls == 0


async def test_no_job_guidance_for_a_job_that_is_unknown_or_not_open(env: Env) -> None:
    record_id = await env.candidate()
    paused = await env.job(status="Paused", **JOB)

    assert await env.guidance.compute(record_id=record_id, job_id=paused) is None
    assert await env.guidance.compute(record_id=record_id, job_id="job-unknown") is None
    assert await env.guidance.compute(record_id="rec-unknown", job_id=None) is None


async def test_guidance_never_uses_a_note(env: Env) -> None:
    """3.7, 6.3: an admin's note raises the score but never shapes a Candidate tip."""
    record_id = await env.candidate()
    job_id = await env.job(required_skills=["terraform"], nice_to_have_skills=[])
    await env.note(record_id, "Showed Terraform at the hackathon; calm under pressure.")

    row = await env.guidance.compute(record_id=record_id, job_id=job_id)

    assert row is not None
    stored = str(row.items)
    assert "hackathon" not in stored and "calm under pressure" not in stored
    # For the candidate's own CV, terraform is still missing.
    assert _items(row)[0]["gap"] == "terraform"
    assert is_self_safe(row.items)


async def test_mark_general_stale_leaves_job_guidance_alone(env: Env) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**JOB)
    general = await env.guidance.compute(record_id=record_id, job_id=None)
    for_job = await env.guidance.compute(record_id=record_id, job_id=job_id)
    assert general is not None and for_job is not None

    marked = await env.guidance.mark_general_stale()
    await env.db.refresh(general)
    await env.db.refresh(for_job)

    assert marked >= 1 and general.stale is True and for_job.stale is False


# --- Candidate read ---------------------------------------------------------------


async def test_get_self_serves_the_stored_guidance_in_the_requested_language(env: Env) -> None:
    account = f"acc-{uuid.uuid4()}"
    record_id = await env.candidate(account=account)
    job_id = await env.job(title="Backend Engineer", **JOB)
    await env.guidance.compute(record_id=record_id, job_id=job_id)
    await env.guidance.compute(record_id=record_id, job_id=None)
    calls = env.model.calls

    for_job = await env.guidance.get_self(session=_session(account), job_id=job_id, language="ar")
    general = await env.guidance.get_self(session=_session(account), job_id=None)

    assert isinstance(for_job, CvGuidanceView) and isinstance(general, CvGuidanceView)
    assert for_job.job is not None and for_job.job.title == "Backend Engineer"
    assert general.job is None and not for_job.stale and not general.stale
    assert "terraform" in for_job.items[0]["title"]
    assert any("؀" <= char <= "ۿ" for char in for_job.items[0]["why"])  # Arabic
    payload = CvGuidanceSelf.model_validate(for_job).model_dump(mode="json")
    assert is_self_safe(payload) and len(payload["items"]) <= 7
    assert env.model.calls == calls  # 7.3: a read never calls the model


async def test_get_self_before_a_cv_is_confirmed(env: Env) -> None:
    """3.5"""
    account = f"acc-{uuid.uuid4()}"
    await env.candidate(account=account, facts=None)

    assert await env.guidance.get_self(session=_session(account), job_id=None) == NotConfirmed()
    assert (
        await env.guidance.get_self(session=_session("acc-nobody"), job_id=None) == NotConfirmed()
    )


async def test_guidance_not_computed_yet_answers_empty_and_stale(env: Env) -> None:
    account = f"acc-{uuid.uuid4()}"
    await env.candidate(account=account)

    view = await env.guidance.get_self(session=_session(account), job_id=None)

    assert view == CvGuidanceView(job=None, items=[], stale=True)


async def test_a_candidate_only_ever_gets_their_own_guidance(env: Env) -> None:
    """3.6"""
    mine = f"acc-{uuid.uuid4()}"
    theirs = f"acc-{uuid.uuid4()}"
    await env.candidate(
        account=mine, key_skills=["Excel"], summary=None, facts={"skill_1": "Excel"}
    )
    their_record = await env.candidate(account=theirs)
    job_id = await env.job(**JOB)
    await env.guidance.compute(record_id=their_record, job_id=job_id)

    view = await env.guidance.get_self(session=_session(mine), job_id=job_id)

    # Mine was never computed; theirs exists for the same job and must not be served.
    assert view == CvGuidanceView(job=view.job, items=[], stale=True)  # type: ignore[union-attr]
    with pytest.raises(NotFound):
        await env.guidance.get_self(session=_session(mine), job_id="job-unknown")


@pytest.mark.parametrize("state", ["Registered", "Under_Review", "Placed"])
async def test_job_guidance_follows_the_rule_for_job_scores(env: Env, state: str) -> None:
    """3.8: no job-specific output while not Approved_Active; general guidance stays."""
    account = f"acc-{uuid.uuid4()}"
    record_id = await env.candidate(account=account, lifecycle_state=state)
    job_id = await env.job(**JOB)
    await env.guidance.compute(record_id=record_id, job_id=None)

    with pytest.raises(NotFound):
        await env.guidance.get_self(session=_session(account), job_id=job_id)
    general = await env.guidance.get_self(session=_session(account), job_id=None)
    assert isinstance(general, CvGuidanceView) and general.items


async def test_a_declined_candidate_gets_no_guidance(env: Env) -> None:
    account = f"acc-{uuid.uuid4()}"
    await env.candidate(account=account, lifecycle_state="Declined")

    with pytest.raises(NotFound):
        await env.guidance.get_self(session=_session(account), job_id=None)


@pytest.mark.parametrize("role", [Role.HL_ADMIN, Role.REFERRER])
async def test_guidance_reads_are_for_candidates_only(env: Env, role: Role) -> None:
    with pytest.raises(Forbidden):
        await env.guidance.get_self(
            session=Session(account_identifier="acc-x", role=role), job_id=None
        )
