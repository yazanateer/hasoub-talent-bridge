"""Thread summaries in both candidate file shapes (threads 5.1, 5.2, 5.9, 4.8, 17.7)."""

from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.candidate_file import FileThreadSummaryAdmin, FileThreadSummarySelf
from app.services.errors import NotFound
from app.services.threads import ThreadService
from tests.conftest import requires_db
from tests.factories import ADMIN, candidate, make_record
from tests.services.test_candidate_file import Env

pytestmark = [pytest.mark.integration, requires_db]

SUMMARY_FIELDS = {"id", "subject", "last_message_at", "message_count"}


def test_summary_shapes_have_exactly_four_fields() -> None:
    assert set(FileThreadSummaryAdmin.model_fields) == SUMMARY_FIELDS
    assert set(FileThreadSummarySelf.model_fields) == SUMMARY_FIELDS


async def test_both_files_list_the_records_threads_in_order(db_session: AsyncSession) -> None:
    env = Env(db_session)
    threads = ThreadService(db_session, env.clock)
    mine = await make_record(db_session, account="cand-1")
    theirs = await make_record(db_session, account="cand-2")
    mine_id, theirs_id = mine.id, theirs.id

    empty = await env.service.get_self_file(session=candidate("cand-1"))
    assert empty.threads == []

    ids = []
    for i in range(3):
        env.clock.advance(timedelta(minutes=1))
        started = await threads.start(
            session=ADMIN,
            record_id=mine_id,
            payload={"subject": f"S{i}", "body": "secret body", "post_key": f"k{i}"},
        )
        ids.append(started.thread.id)
    env.clock.advance(timedelta(minutes=1))
    await threads.post(
        session=candidate("cand-1"),
        record_id=None,
        thread_id=ids[0],
        payload={"body": "reply", "post_key": "r"},
    )
    await threads.start(
        session=ADMIN,
        record_id=theirs_id,
        payload={"subject": "Other", "body": "x", "post_key": "o"},
    )

    admin_file = await env.service.get_admin_file(session=ADMIN, record_id=mine_id)
    self_file = await env.service.get_self_file(session=candidate("cand-1"))
    expected = [ids[0], ids[2], ids[1]]
    assert [t.id for t in admin_file.threads] == expected
    assert [t.id for t in self_file.threads] == expected
    assert self_file.threads[0].message_count == 2
    dumped = self_file.model_dump_json()
    assert "secret body" not in dumped and "admin-1" not in dumped and "Other" not in dumped


async def test_erased_record_has_no_file(db_session: AsyncSession) -> None:
    env = Env(db_session)
    record = await make_record(db_session, account="gone", erased_at=env.clock())
    with pytest.raises(NotFound):
        await env.service.get_admin_file(session=ADMIN, record_id=record.id)
    with pytest.raises(NotFound):
        await env.service.get_self_file(session=candidate("gone"))
