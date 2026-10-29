import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_account_service, require_role
from app.models.enums import Role
from app.schemas.auth import (
    AccountRead,
    AdminCreateAccountRequest,
    ChangeRoleRequest,
    SetAccountStateRequest,
)
from app.schemas.errors import ErrorResponse
from app.services.accounts import AccountService
from app.services.session import Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422)
}

# Router-level role checks. The service layer re-checks the actor and applies the
# row-level rule independently (Requirement 8.9).
any_role = require_role(Role.HL_ADMIN, Role.CANDIDATE, Role.REFERRER)
admin_only = require_role(Role.HL_ADMIN)


@router.get("", response_model=list[AccountRead], responses=_errors)
async def list_accounts(
    email: str | None = Query(default=None, max_length=254),
    session: Session = Depends(any_role),  # noqa: B008
    accounts: AccountService = Depends(get_account_service),  # noqa: B008
) -> list[AccountRead]:
    rows = await accounts.list_accounts(actor=session, email=email)
    return [AccountRead.model_validate(row) for row in rows]


@router.get("/{account_id}", response_model=AccountRead, responses=_errors)
async def get_account(
    account_id: uuid.UUID,
    session: Session = Depends(any_role),  # noqa: B008
    accounts: AccountService = Depends(get_account_service),  # noqa: B008
) -> AccountRead:
    """Account resolution read: email and preferred_locale by id (transactional-email 8.1).

    Admins can read any account; everyone else only their own (404 otherwise).
    """
    account = await accounts.get_account(actor=session, account_id=account_id)
    return AccountRead.model_validate(account)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=AccountRead, responses=_errors)
async def create_account(
    body: AdminCreateAccountRequest,
    session: Session = Depends(admin_only),  # noqa: B008
    accounts: AccountService = Depends(get_account_service),  # noqa: B008
) -> AccountRead:
    account = await accounts.admin_create_account(
        actor=session, email=body.email, password=body.password, role=body.role
    )
    return AccountRead.model_validate(account)


@router.patch("/{account_id}/role", response_model=AccountRead, responses=_errors)
async def change_role(
    account_id: uuid.UUID,
    body: ChangeRoleRequest,
    session: Session = Depends(admin_only),  # noqa: B008
    accounts: AccountService = Depends(get_account_service),  # noqa: B008
) -> AccountRead:
    account = await accounts.change_role(actor=session, target=account_id, role=body.role)
    return AccountRead.model_validate(account)


@router.patch("/{account_id}/state", response_model=AccountRead, responses=_errors)
async def set_account_state(
    account_id: uuid.UUID,
    body: SetAccountStateRequest,
    session: Session = Depends(admin_only),  # noqa: B008
    accounts: AccountService = Depends(get_account_service),  # noqa: B008
) -> AccountRead:
    account = await accounts.set_account_state(
        actor=session, target=account_id, state=body.account_state
    )
    return AccountRead.model_validate(account)
