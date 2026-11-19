"""HL_Notification_Recipients internal contract, v1 (threads Requirements 14.11, 19.6, 19.13).

Service-to-service only, authenticated by X-Internal-Api-Key and never routed
publicly. The key check is a router dependency, so a missing or wrong key (with
or without a user bearer token) is 401 and runs no lookup. Additive: no
existing contract changes (19.14).
"""

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_account_service
from app.api.internal_accounts import require_internal_api_key
from app.schemas.errors import ErrorResponse
from app.schemas.hl_recipients import HlRecipientRead, HlRecipientsRead
from app.services.accounts import AccountService

router = APIRouter(dependencies=[Depends(require_internal_api_key)])

_errors: dict[int | str, dict[str, Any]] = {401: {"model": ErrorResponse}}


@router.get("/hl-recipients", response_model=HlRecipientsRead, responses=_errors)
async def list_hl_recipients(
    accounts: AccountService = Depends(get_account_service),  # noqa: B008
) -> HlRecipientsRead:
    """Every Active HL_Admin's account id, email and locale; an empty list when none."""
    contacts = await accounts.active_admin_contacts()
    return HlRecipientsRead(
        recipients=[
            HlRecipientRead.model_validate(
                {"account_id": account_id, "email": c.email, "locale": c.preferred_locale}
            )
            for account_id, c in contacts
        ]
    )
