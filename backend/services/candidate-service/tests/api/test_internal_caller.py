"""require_internal_caller branches; pure, no database and no identity-service."""

import pytest
from fastapi.security import HTTPAuthorizationCredentials

from app.api.deps import require_internal_caller
from app.services.errors import AuthenticationRequired, Forbidden
from tests.factories import settings

TOKEN = "internal-token"
BEARER = HTTPAuthorizationCredentials(scheme="Bearer", credentials="user-token")


async def test_valid_credential_is_accepted_even_alongside_a_bearer() -> None:
    cfg = settings(internal_ai_notes_token=TOKEN)
    await require_internal_caller(credential=TOKEN, bearer=None, settings=cfg)
    await require_internal_caller(credential=TOKEN, bearer=BEARER, settings=cfg)


@pytest.mark.parametrize("credential", [None, "wrong", ""])
async def test_user_session_without_valid_credential_is_forbidden(credential: str | None) -> None:
    with pytest.raises(Forbidden):
        await require_internal_caller(
            credential=credential, bearer=BEARER, settings=settings(internal_ai_notes_token=TOKEN)
        )


@pytest.mark.parametrize("credential", [None, "wrong", ""])
async def test_nothing_valid_is_unauthenticated(credential: str | None) -> None:
    with pytest.raises(AuthenticationRequired):
        await require_internal_caller(
            credential=credential, bearer=None, settings=settings(internal_ai_notes_token=TOKEN)
        )


@pytest.mark.parametrize("configured", [None, ""])
async def test_disabled_contract_accepts_nobody(configured: str | None) -> None:
    cfg = settings(internal_ai_notes_token=configured)
    with pytest.raises(AuthenticationRequired):
        await require_internal_caller(credential="", bearer=None, settings=cfg)
    with pytest.raises(Forbidden):
        await require_internal_caller(credential="anything", bearer=BEARER, settings=cfg)
