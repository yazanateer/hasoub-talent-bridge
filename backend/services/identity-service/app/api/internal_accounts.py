"""Service-to-service account reads (one-on-one-scheduling).

Authenticated by a shared secret header, not a user session, so a caller with no
user (a scheduled reminder) can address email. Never routed publicly.
"""

import hmac
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header

from app.api.deps import get_account_service
from app.core.config import Settings, get_settings
from app.schemas.auth import AccountContactRead
from app.schemas.errors import ErrorResponse
from app.services.accounts import AccountService
from app.services.errors import AuthenticationRequired

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 404, 422)
}


def require_internal_api_key(
    x_internal_api_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> None:
    """401 unless the header equals IDENTITY_INTERNAL_API_KEY (constant-time compare)."""
    expected = settings.identity_internal_api_key.encode("utf-8")
    presented = (x_internal_api_key or "").encode("utf-8")
    if not presented or not hmac.compare_digest(presented, expected):
        raise AuthenticationRequired("A valid internal API key is required.")


@router.get(
    "/accounts/{account_id}/contact",
    response_model=AccountContactRead,
    responses=_errors,
    dependencies=[Depends(require_internal_api_key)],
)
async def get_account_contact(
    account_id: uuid.UUID,
    accounts: AccountService = Depends(get_account_service),  # noqa: B008
) -> AccountContactRead:
    """``{email, preferred_locale}`` of an Active account; 404 for unknown or non-Active."""
    contact = await accounts.get_contact(account_id=account_id)
    return AccountContactRead.model_validate(
        {"email": contact.email, "preferred_locale": contact.preferred_locale}
    )
