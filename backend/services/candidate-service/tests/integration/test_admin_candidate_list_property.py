# Feature: ui-integration-and-demo-readiness, Property 7:
# Candidate list is the ordered, complete, stable match set
"""Validates requirements 6.1 and 13.7 against a real database."""

import uuid
from datetime import timedelta

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_record import CandidateRecord
from app.models.enums import LifecycleState
from app.services.candidates import CandidateService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW
from tests.factories import settings as service_settings
from tests.fakes.recording import FixedClock, RecordingNotifier

pytestmark = [pytest.mark.integration, requires_db]

NAMES = st.text(alphabet="abcXYZ%_ ", min_size=1, max_size=8)
RECORD = st.tuples(
    NAMES,
    st.sampled_from(list(LifecycleState)),
    st.integers(min_value=0, max_value=3),  # few distinct times: many ties
    st.booleans(),  # erased
    st.booleans(),  # current
)


@settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    records=st.lists(RECORD, max_size=12),
    state=st.none() | st.sampled_from(list(LifecycleState)),
    text=st.none() | st.text(alphabet="abcxyz%_", min_size=1, max_size=3),
    page_size=st.integers(min_value=1, max_value=100),
)
async def test_pages_concatenate_to_the_exact_ordered_match_set(
    db_session: AsyncSession,
    records: list[tuple[str, LifecycleState, int, bool, bool]],
    state: LifecycleState | None,
    text: str | None,
    page_size: int,
) -> None:
    savepoint = await db_session.begin_nested()
    try:
        for index, (name, lifecycle, minute, erased, current) in enumerate(records):
            db_session.add(
                CandidateRecord(
                    id=uuid.uuid4(),
                    account_identifier=f"prop-{uuid.uuid4().hex[:8]}-{index}",
                    is_current=current,
                    full_name=name,
                    contact_email="p@example.org",
                    phone_number="+972500000000",
                    location="Haifa",
                    years_experience=1,
                    lifecycle_state=lifecycle,
                    created_at=NOW + timedelta(minutes=minute),
                    erased_at=NOW if erased else None,
                )
            )
        await db_session.flush()

        everything = (await db_session.scalars(select(CandidateRecord))).all()
        expected = sorted(
            (
                r
                for r in everything
                if r.is_current
                and r.erased_at is None
                and (state is None or r.lifecycle_state == state)
                and (text is None or text.lower() in r.full_name.lower())
            ),
            key=lambda r: (r.created_at, str(r.id)),
        )

        service = CandidateService(
            db_session, RecordingNotifier(), service_settings(), FixedClock(NOW)
        )
        # The service commits its audit rows; keep them inside this savepoint.
        service._audit.commit = db_session.flush  # type: ignore[method-assign]

        async def collect() -> tuple[list[uuid.UUID], set[int]]:
            seen: list[uuid.UUID] = []
            totals: set[int] = set()
            cursor = None
            while True:
                page = await service.list_candidates(
                    session=ADMIN,
                    state=state,
                    name_contains=text,
                    limit=page_size,
                    cursor=cursor,
                )
                totals.add(page.total)
                seen += [r.id for r in page.items]
                cursor = page.next_cursor
                if cursor is None:
                    return seen, totals

        first, totals = await collect()
        second, _ = await collect()
        # Postgres orders uuids bytewise, which matches their string order.
        assert first == [r.id for r in expected]
        assert len(set(first)) == len(first)
        assert totals == {len(expected)}
        assert second == first
    finally:
        await savepoint.rollback()
