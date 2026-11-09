"""Builders shared by the candidate-file-and-admin-notes tests."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.candidate_record import CandidateRecord
from app.models.enums import LifecycleState
from app.services.session import Role, Session

NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)

ADMIN = Session(account_identifier="admin-1", role=Role.HL_ADMIN)
OTHER_ADMIN = Session(account_identifier="admin-2", role=Role.HL_ADMIN)
REFERRER = Session(account_identifier="ref-1", role=Role.REFERRER)


def candidate(account: str = "cand-1") -> Session:
    return Session(account_identifier=account, role=Role.CANDIDATE)


def settings(**overrides: object) -> Settings:
    return Settings(database_url="postgresql+asyncpg://unused/x", **overrides)  # type: ignore[arg-type]


async def make_record(db: AsyncSession, account: str = "cand-1", **fields: Any) -> CandidateRecord:
    values: dict[str, Any] = {
        "full_name": "Dana",
        "contact_email": "dana@example.com",
        "phone_number": "+972500000000",
        "location": "Haifa",
        "years_experience": 3,
        "lifecycle_state": LifecycleState.REGISTERED,
        **fields,
    }
    record = CandidateRecord(id=uuid.uuid4(), account_identifier=account, is_current=True, **values)
    db.add(record)
    await db.commit()
    return record
