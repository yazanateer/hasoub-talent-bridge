"""SqlDeliveryStore in ai-matching-service's database (job-alerts 3.3, NFR 2.2).

The store is application-service's, copied as the design says; this checks it
against this service's own ``email_delivery`` table.
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from shared.email.store import DeliveryState, DeliveryStatus
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.email_delivery import SqlDeliveryStore
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]


@pytest.fixture
async def store(db_session: AsyncSession) -> AsyncIterator[SqlDeliveryStore]:
    # Every store session joins the test's rolled-back transaction.
    sessions = async_sessionmaker(
        bind=db_session.bind, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    yield SqlDeliveryStore(sessions)


def _state(status: DeliveryStatus, attempts: int, at: datetime) -> DeliveryState:
    return DeliveryState(
        idempotency_key="job-alert:2026-11-28:acc-1",
        status=status,
        attempts=attempts,
        template_id="job_alert",
        recipient_ref="ref-hash",
        correlation_ref="job-alert:2026-11-28:acc-1",
        actor_id=None,
        outcome=None,
        created_at=at,
        updated_at=at,
    )


async def test_a_delivery_is_stored_updated_and_found(
    store: SqlDeliveryStore, db_session: AsyncSession
) -> None:
    now = datetime.now(UTC)
    await store.upsert(_state(DeliveryStatus.QUEUED, 0, now))
    await store.upsert(_state(DeliveryStatus.SENT, 1, now))

    found = await store.find_active("job-alert:2026-11-28:acc-1", within_seconds=600)
    assert found is not None and (found.status, found.attempts) == (DeliveryStatus.SENT, 1)
    count = await db_session.scalar(text("SELECT count(*) FROM email_delivery"))
    assert count == 1


async def test_an_old_delivery_is_outside_the_window(store: SqlDeliveryStore) -> None:
    await store.upsert(_state(DeliveryStatus.SENT, 1, datetime.now(UTC) - timedelta(hours=2)))
    assert await store.find_active("job-alert:2026-11-28:acc-1", within_seconds=600) is None
