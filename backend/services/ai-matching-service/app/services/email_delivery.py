"""SQL-backed DeliveryStore for the shared Email_Capability (job-alerts 3.3).

Copied from application-service's store, as the design says: each service keeps
its own delivery records in its own database.

Each call opens its own session, so delivery bookkeeping commits independently
of, and can never roll back, the business transaction that triggered the email.
"""

from datetime import timedelta

from shared.email.store import DeliveryState, utc_now
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.email_delivery import EmailDeliveryRecord


class SqlDeliveryStore:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def find_active(
        self, idempotency_key: str, *, within_seconds: int
    ) -> DeliveryState | None:
        cutoff = utc_now() - timedelta(seconds=within_seconds)
        async with self._sessionmaker() as db:
            row = await db.scalar(
                select(EmailDeliveryRecord)
                .where(
                    EmailDeliveryRecord.idempotency_key == idempotency_key,
                    EmailDeliveryRecord.created_at >= cutoff,
                )
                .order_by(EmailDeliveryRecord.created_at.desc())
                .limit(1)
            )
            return None if row is None else _to_state(row)

    async def upsert(self, state: DeliveryState) -> None:
        # One row per Transactional_Email: its key plus the moment it was queued.
        async with self._sessionmaker() as db:
            row = await db.scalar(
                select(EmailDeliveryRecord).where(
                    EmailDeliveryRecord.idempotency_key == state.idempotency_key,
                    EmailDeliveryRecord.created_at == state.created_at,
                )
            )
            if row is None:
                row = EmailDeliveryRecord(
                    idempotency_key=state.idempotency_key,
                    template_id=state.template_id,
                    recipient_ref=state.recipient_ref,
                    correlation_ref=state.correlation_ref,
                    actor_id=state.actor_id,
                    created_at=state.created_at,
                )
                db.add(row)
            row.status = state.status
            row.attempts = state.attempts
            row.outcome = state.outcome
            row.updated_at = state.updated_at
            await db.commit()


def _to_state(row: EmailDeliveryRecord) -> DeliveryState:
    return DeliveryState(
        idempotency_key=row.idempotency_key,
        status=row.status,
        attempts=row.attempts,
        template_id=row.template_id,
        recipient_ref=row.recipient_ref,
        correlation_ref=row.correlation_ref,
        actor_id=row.actor_id,
        outcome=row.outcome,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
