"""Read-only questions about an Account's Google link (google-sign-in 4.3)."""

import uuid

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.linked_identity import GOOGLE, LinkedIdentity


async def has_google_link(db: AsyncSession, account_id: uuid.UUID) -> bool:
    linked = await db.scalar(
        select(
            exists().where(
                LinkedIdentity.account_id == account_id, LinkedIdentity.provider == GOOGLE
            )
        )
    )
    return bool(linked)
