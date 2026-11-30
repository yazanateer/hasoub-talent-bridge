import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.account import Account
from app.models.enums import AccountState, Role
from app.services import audit
from app.services.audit import AuditService
from app.services.auth import find_account_by_email
from app.services.auth_provider import AuthProvider
from app.services.errors import ValidationFailed
from app.services.passwords import check_password_policy, normalize_email


@dataclass(frozen=True)
class SeedResult:
    account: Account
    created: bool


async def seed_admin(
    db: AsyncSession,
    provider: AuthProvider,
    settings: Settings,
    clock: Clock = utcnow,
) -> SeedResult:
    """Provision the seed HL_Admin from SEED_ADMIN_* settings. Idempotent."""
    if not settings.seed_admin_email:
        raise ValidationFailed("SEED_ADMIN_EMAIL is not set.", field="SEED_ADMIN_EMAIL")
    if not settings.seed_admin_password:
        raise ValidationFailed("SEED_ADMIN_PASSWORD is not set.", field="SEED_ADMIN_PASSWORD")

    existing = await find_account_by_email(db, settings.seed_admin_email)
    if existing is not None:
        return SeedResult(account=existing, created=False)

    check_password_policy(settings.seed_admin_password, settings, field="SEED_ADMIN_PASSWORD")
    account_id = uuid.uuid4()
    account = Account(
        id=account_id,
        email=settings.seed_admin_email.strip(),
        email_normalized=normalize_email(settings.seed_admin_email),
        hashed_password=await provider.create_user(
            account_id=str(account_id),
            email=settings.seed_admin_email.strip(),
            password=settings.seed_admin_password,
            role=Role.HL_ADMIN,
        ),
        role=Role.HL_ADMIN,
        account_state=AccountState.ACTIVE,
    )
    db.add(account)
    await db.flush()
    await AuditService(db, clock).record(
        action=audit.ACCOUNT_CREATED,
        actor_account_id=account.id,
        target_account_id=account.id,
        after={
            "role": Role.HL_ADMIN.value,
            "account_state": AccountState.ACTIVE.value,
            "seed": True,
        },
    )
    await db.commit()
    return SeedResult(account=account, created=True)
