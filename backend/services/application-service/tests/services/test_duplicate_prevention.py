"""One application per Candidate per job, permanently (Requirement 2, A5)."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.application import Application, ApplicationColumnImmutable
from app.models.enums import ApplicationStatus
from app.schemas.candidate import ApplyIn, StatusChangeIn
from tests.conftest import Env, requires_db
from tests.fakes import admin, candidate

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus


async def test_direct_insert_of_a_duplicate_pair_raises_at_the_database(env: Env) -> None:
    me = candidate()
    job = env.jobs.add()
    await env.apply(me, job.id)
    async with env.sessionmaker() as db:
        db.add(
            Application(
                id=uuid.uuid4(),
                candidate_account_id=me.account_id,
                job_id=job.id,
                status=S.INTERESTED,
                created_at=env.clock.now,
                status_changed_at=env.clock.now,
            )
        )
        with pytest.raises(IntegrityError, match="uq_application_candidate_job"):
            await db.commit()


@pytest.mark.parametrize("ended_as", [S.WITHDRAWN, S.REJECTED, S.STALE, S.DECLINED_BY_CANDIDATE])
async def test_a_finished_or_stale_application_still_blocks_a_second_one(
    env: Env, ended_as: ApplicationStatus
) -> None:
    me = candidate()
    job = env.jobs.add()
    application_id = await env.new_application(me, S.SUBMITTED, job_id=job.id)
    if ended_as is S.STALE:
        env.clock.advance(days=30)
        await env.sweep().run_once()
    else:
        await env.override(admin(), application_id, ended_as)
    assert (await env.row(application_id)).status is ended_as

    again = await env.apply(me, job.id)

    assert again.created is False
    assert again.application.id == application_id
    assert again.application.status is ended_as
    assert len(await env.rows()) == 1


async def test_a_reposted_job_is_a_new_job_the_candidate_can_apply_to(env: Env) -> None:
    me = candidate()
    old = env.jobs.add()
    first = await env.new_application(me, S.WITHDRAWN, job_id=old.id)
    env.jobs.set_open(old.id, False)
    reposted = env.jobs.add(title=old.title, company_name=old.company_name)

    second = await env.apply(me, reposted.id)

    assert second.created is True and second.application.id != first
    assert len(await env.rows()) == 2


async def test_another_candidate_can_apply_to_the_same_job(env: Env) -> None:
    job = env.jobs.add()
    a = await env.apply(candidate(), job.id)
    b = await env.apply(candidate(), job.id)
    assert a.created and b.created and a.application.id != b.application.id


async def test_candidate_and_job_cannot_be_changed_through_any_schema_or_the_model(
    env: Env,
) -> None:
    assert set(StatusChangeIn.model_fields) == {"status"}
    assert set(ApplyIn.model_fields) == {"job_id"}
    application_id = await env.new_application(candidate())
    row = await env.row(application_id)
    with pytest.raises(ApplicationColumnImmutable):
        row.job_id = uuid.uuid4()
    with pytest.raises(ApplicationColumnImmutable):
        row.candidate_account_id = uuid.uuid4()
